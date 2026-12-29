from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from backend.analysis.project_analyzer import ProjectAnalyzer
from backend.ml.cvefixes_inference import CVEFixesInferenceService
from backend.services.risk_fusion import build_scan, fuse
from evaluation.metrics import compute_classification_metrics

GNN_WEIGHTS = [round(w, 1) for w in np.arange(0.2, 0.91, 0.1)]  # 0.2 .. 0.9


def append_history(history_path: Path, record: dict) -> None:
    """Append a single experiment run to history.jsonl (never overwrites old runs)."""
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def run_weight_sweep(
    repo_root: Path,
    labels_csv: Path,
    out_dir: Path,
    run_tag: str = "sweep",
) -> list[dict]:
    root = repo_root.resolve()
    analyzer = ProjectAnalyzer(root)
    results = analyzer.analyze()

    scan = build_scan(
        analyzer,
        results,
        root,
        gnn_service=CVEFixesInferenceService(),
        repo_ref={"repo_path": str(root)},
        top_n=100_000,
        explain_top=0,
    )

    by_key = {(r["file"], r["function"]): r for r in scan["functions"]}

    rows = []
    with labels_csv.open(encoding="utf-8", newline="") as f:
        for entry in csv.DictReader(f):
            key = (entry["file_path"].strip(), entry["function_name"].strip())
            expected = entry["expected_label"].strip().upper()
            r = by_key.get(key)
            if r is not None and r["gnn_risk_percent"] is not None:
                rows.append((expected, r))

    if not rows:
        raise RuntimeError("No matched functions with GNN scores found.")

    y_true = [exp for exp, _ in rows]
    sweep_rows: list[dict] = []
    timestamp = datetime.now(timezone.utc).isoformat()
    history_path = out_dir / "history.jsonl"

    for gnn_w in GNN_WEIGHTS:
        static_w = round(1.0 - gnn_w, 2)
        preds, probs = [], []
        for _, r in rows:
            fused = fuse(
                r["structural_score"],
                r["vulnerability_score"],
                gnn=r["gnn_risk_percent"],
                weight=static_w,
            )
            preds.append(fused["level"])
            probs.append(fused["final_risk_percent"] / 100.0)

        m = compute_classification_metrics(y_true, preds, y_prob_risky=probs)
        record = {
            "timestamp": timestamp,
            "run_tag": run_tag,
            "model": f"hybrid_gnn_w_{gnn_w}",
            "gnn_weight": gnn_w,
            "static_weight": static_w,
            "samples": len(rows),
            "accuracy": m["accuracy"],
            "macro_precision": m["macro"]["precision"],
            "macro_recall": m["macro"]["recall"],
            "macro_f1": m["macro"]["f1"],
            "weighted_f1": m["weighted"]["f1"],
            "binary_recall": m["binary_safe_vs_risky"]["recall"],
            "roc_auc": m["binary_safe_vs_risky"]["roc_auc"],
        }
        sweep_rows.append(record)
        append_history(history_path, record)

    # Save sweep CSV for easy pasting into reports / Excel
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"{run_tag}_gnn_weight_sweep.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(sweep_rows[0].keys()))
        writer.writeheader()
        writer.writerows(sweep_rows)

    # Plot ROC-AUC, Macro F1, and Accuracy vs GNN weight
    xs = [r["gnn_weight"] for r in sweep_rows]
    plt.figure(figsize=(8, 5))
    plt.plot(xs, [r["accuracy"] for r in sweep_rows], marker="o", label="Accuracy")
    plt.plot(xs, [r["macro_f1"] for r in sweep_rows], marker="s", label="Macro F1")
    plt.plot(xs, [r["roc_auc"] for r in sweep_rows], marker="^", label="ROC-AUC")
    plt.xlabel("GNN Weight (1 - static_weight)")
    plt.ylabel("Score")
    plt.title(f"Hybrid Fusion Sweep ({run_tag}, n={len(rows)})")
    plt.ylim(0.0, 1.05)
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_dir / f"{run_tag}_gnn_weight_sweep.png", dpi=150)
    plt.close()

    best = max(sweep_rows, key=lambda r: (r["macro_f1"], r["roc_auc"] or 0.0))
    print(f"Best GNN weight: {best['gnn_weight']} (static={best['static_weight']}) "
          f"| Acc={best['accuracy']:.4f} | Macro F1={best['macro_f1']:.4f} | AUC={best['roc_auc']}")
    print(f"Saved: {csv_path}, {out_dir / f'{run_tag}_gnn_weight_sweep.png'}, and {history_path}")
    return sweep_rows


def log_model_result(
    out_dir: Path,
    model_name: str,
    y_true_path: Path,
    y_pred_path: Path,
    run_tag: str = "baseline",
) -> None:
    """Save metrics for any external model (e.g., GNN, XGBoost, Decision Tree)."""
    y_true = [line.strip().upper() for line in y_true_path.read_text().splitlines() if line.strip()]
    y_pred = [line.strip().upper() for line in y_pred_path.read_text().splitlines() if line.strip()]
    m = compute_classification_metrics(y_true, y_pred)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "run_tag": run_tag,
        "model": model_name,
        "samples": len(y_true),
        "accuracy": m["accuracy"],
        "macro_precision": m["macro"]["precision"],
        "macro_recall": m["macro"]["recall"],
        "macro_f1": m["macro"]["f1"],
        "weighted_f1": m["weighted"]["f1"],
        "binary_recall": m["binary_safe_vs_risky"]["recall"],
        "roc_auc": m["binary_safe_vs_risky"]["roc_auc"],
    }
    history_path = out_dir / "history.jsonl"
    append_history(history_path, record)
    print(f"Logged {model_name} -> {history_path}: Acc={record['accuracy']:.4f}, Macro F1={record['macro_f1']:.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--tag", type=str, default="test_repo")
    args = parser.parse_args()
    run_weight_sweep(args.repo, args.labels, args.out, run_tag=args.tag)