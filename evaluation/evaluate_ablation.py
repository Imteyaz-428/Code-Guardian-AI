from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from backend.analysis.project_analyzer import ProjectAnalyzer
from backend.ml.cvefixes_inference import CVEFixesInferenceService
from backend.services.risk_fusion import build_scan, fuse, level_for
from evaluation.metrics import (
    compute_classification_metrics,
    save_confusion_matrix_png,
    save_results,
)


def run_ablation(
    repo_root: Path,
    ground_truth_csv: Path,
    output_dir: Path,
    static_weight: float = 0.6,
) -> dict:
    """
    ground_truth_csv columns:
        file_path,function_name,expected_label
    where expected_label is one of: LOW, MEDIUM, HIGH, CRITICAL
    """
    root = repo_root.resolve()
    analyzer = ProjectAnalyzer(root)
    results = analyzer.analyze()

    gnn_service = CVEFixesInferenceService()
    scan = build_scan(
        analyzer,
        results,
        root,
        gnn_service=gnn_service,
        repo_ref={"repo_path": str(root)},
        top_n=10_000,
        explain_top=0,
    )

    by_key = {
        (row["file"], row["function"]): row
        for row in scan["functions"]
    }

    y_true: list[str] = []
    pred_static: list[str] = []
    pred_gnn: list[str] = []
    pred_hybrid: list[str] = []
    prob_static: list[float] = []
    prob_gnn: list[float] = []
    prob_hybrid: list[float] = []

    skipped = 0
    with ground_truth_csv.open(encoding="utf-8", newline="") as f:
        for entry in csv.DictReader(f):
            key = (entry["file_path"].strip(), entry["function_name"].strip())
            expected = entry["expected_label"].strip().upper()
            row = by_key.get(key)
            if row is None:
                skipped += 1
                continue

            # 1. Static only
            s_only = fuse(row["structural_score"], row["vulnerability_score"], gnn=None)
            # 2. GNN only
            g_score = row["gnn_risk_percent"]
            if g_score is None:
                skipped += 1
                continue
            g_label = row["gnn_label"] or level_for(g_score)
            # 3. Hybrid fusion (uses your risk_fusion.fuse)
            h_res = fuse(
                row["structural_score"],
                row["vulnerability_score"],
                gnn=g_score,
                weight=static_weight,
            )

            y_true.append(expected)
            pred_static.append(s_only["level"])
            prob_static.append(s_only["final_risk_percent"] / 100.0)

            pred_gnn.append(g_label)
            prob_gnn.append(g_score / 100.0)

            pred_hybrid.append(h_res["level"])
            prob_hybrid.append(h_res["final_risk_percent"] / 100.0)

    if not y_true:
        raise RuntimeError(
            "No ground-truth entries matched analyzed functions. "
            "Check file_path (POSIX relative to repo_root) and function_name."
        )

    summary = {
        "repo_root": str(root),
        "samples_evaluated": len(y_true),
        "samples_skipped": skipped,
        "static_weight": static_weight,
        "gnn_available": scan["summary"]["gnn_available"],
        "gnn_note": scan["gnn_note"],
        "models": {},
    }

    for name, preds, probs in [
        ("static_only", pred_static, prob_static),
        ("gnn_only", pred_gnn, prob_gnn),
        ("hybrid_fusion", pred_hybrid, prob_hybrid),
    ]:
        metrics = compute_classification_metrics(y_true, preds, y_prob_risky=probs)
        summary["models"][name] = metrics
        save_results(metrics, output_dir, name)
        save_confusion_matrix_png(
            y_true,
            preds,
            output_dir / f"{name}_confusion_matrix.png",
            title=f"Code Guardian AI — {name}",
        )

    (output_dir / "ablation_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Static vs GNN vs Hybrid ablation.")
    parser.add_argument("--repo", type=Path, required=True, help="Path to target repository.")
    parser.add_argument("--labels", type=Path, required=True, help="Path to ground_truth.csv.")
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--static-weight", type=float, default=0.6)
    args = parser.parse_args()

    result = run_ablation(args.repo, args.labels, args.out, static_weight=args.static_weight)
    print(f"Evaluated {result['samples_evaluated']} functions (skipped {result['samples_skipped']}).")
    for model_name, m in result["models"].items():
        print(
            f"  {model_name:14s} | Acc: {m['accuracy']:.4f} | "
            f"Macro F1: {m['macro']['f1']:.4f} | "
            f"Binary Recall: {m['binary_safe_vs_risky']['recall']:.4f} | "
            f"ROC-AUC: {m['binary_safe_vs_risky']['roc_auc']}"
        )