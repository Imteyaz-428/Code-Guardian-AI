from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier

try:
    from xgboost import XGBClassifier
except ImportError:
    XGBClassifier = None

from backend.analysis.graph_dataset import GraphDatasetBuilder
from backend.analysis.project_analyzer import ProjectAnalyzer
from evaluation.metrics import LABELS, compute_classification_metrics
from evaluation.sweep_and_log import append_history

LABEL_TO_ID = {label: i for i, label in enumerate(LABELS)}
ID_TO_LABEL = {i: label for i, label in enumerate(LABELS)}


def extract_function_features(
    repo_root: Path, labels_csv: Path
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Aggregate each function's 23-dim node features by mean (matching GNN aggregation)."""
    root = repo_root.resolve()
    analyzer = ProjectAnalyzer(root)
    analyzer.analyze()

    if analyzer.unified_code_graph is None:
        raise RuntimeError("No unified code graph was produced.")

    graph = GraphDatasetBuilder.from_graph(analyzer.unified_code_graph)
    graph.validate()

    by_fid: dict[str, list[list[float]]] = defaultdict(list)
    for feats, meta in zip(graph.node_features, graph.node_metadata):
        fid = meta.get("function_id")
        if fid:
            by_fid[fid].append(feats)

    by_key: dict[tuple[str, str], np.ndarray] = {}
    for fid, rows in by_fid.items():
        if "::" in fid:
            file_rel, func_name = fid.split("::", 1)
            by_key[(file_rel, func_name)] = np.mean(
                np.array(rows, dtype=np.float32), axis=0
            )

    X, y, names = [], [], []
    with labels_csv.open(encoding="utf-8", newline="") as f:
        for entry in csv.DictReader(f):
            key = (entry["file_path"].strip(), entry["function_name"].strip())
            label = entry["expected_label"].strip().upper()
            if key in by_key and label in LABEL_TO_ID:
                X.append(by_key[key])
                y.append(LABEL_TO_ID[label])
                names.append(f"{key[0]}::{key[1]}")

    if not X:
        raise RuntimeError("No matched functions found in graph.")

    return np.vstack(X), np.array(y, dtype=np.int64), names


def train_and_evaluate(
    repo_root: Path,
    labels_csv: Path,
    out_dir: Path,
    model_dir: Path,
    test_size: float = 0.3,
    run_tag: str = "trained_baselines",
) -> None:
    X, y, _ = extract_function_features(repo_root, labels_csv)

    # Use stratified split when every class has >= 2 samples; otherwise random split
    counts = np.bincount(y)
    can_stratify = np.all(counts[counts > 0] >= 2)
    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=42,
        stratify=y if can_stratify else None,
    )

    model_dir.mkdir(parents=True, exist_ok=True)
    history_path = out_dir / "history.jsonl"
    timestamp = datetime.now(timezone.utc).isoformat()
    y_test_str = [ID_TO_LABEL[int(i)] for i in y_test]

    models: dict[str, object] = {
        "decision_tree": DecisionTreeClassifier(max_depth=6, random_state=42),
    }
    if XGBClassifier is not None:
        models["xgboost"] = XGBClassifier(
            n_estimators=100,
            max_depth=4,
            learning_rate=0.1,
            eval_metric="mlogloss",
            random_state=42,
        )
    else:
        print("xgboost not installed; run `pip install xgboost` to include it.")

    print(f"Split: train={len(X_train)} | test={len(X_test)} (stratified={can_stratify})")

    for name, clf in models.items():
        if name == "xgboost":
            # Map training labels to contiguous 0..k-1 for XGBoost
            classes = np.unique(y_train)
            to_local = {int(c): i for i, c in enumerate(classes)}
            y_train_local = np.array([to_local[int(c)] for c in y_train])
            clf.fit(X_train, y_train_local)
            preds_local = clf.predict(X_test)
            y_pred_ids = np.array([classes[int(p)] for p in preds_local])
            artifact = {"model": clf, "classes": classes}
        else:
            clf.fit(X_train, y_train)
            y_pred_ids = clf.predict(X_test)
            artifact = {"model": clf}

        # Save trained model artifact
        model_path = model_dir / f"{name}.joblib"
        joblib.dump(artifact, model_path)

        y_pred_str = [ID_TO_LABEL[int(i)] for i in y_pred_ids]
        m = compute_classification_metrics(y_test_str, y_pred_str)

        record = {
            "timestamp": timestamp,
            "run_tag": run_tag,
            "model": name,
            "train_samples": len(X_train),
            "test_samples": len(X_test),
            "accuracy": m["accuracy"],
            "macro_precision": m["macro"]["precision"],
            "macro_recall": m["macro"]["recall"],
            "macro_f1": m["macro"]["f1"],
            "weighted_f1": m["weighted"]["f1"],
            "binary_recall": m["binary_safe_vs_risky"]["recall"],
            "roc_auc": m["binary_safe_vs_risky"]["roc_auc"],
            "artifact_path": str(model_path),
        }
        append_history(history_path, record)
        print(
            f"{name:14s} | Test Acc: {record['accuracy']:.4f} | "
            f"Macro F1: {record['macro_f1']:.4f} | "
            f"Binary Recall: {record['binary_recall']:.4f} | saved -> {model_path}"
        )

    print(f"Saved metrics to {history_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--model-dir", type=Path, default=Path("artifacts/baselines"))
    parser.add_argument("--test-size", type=float, default=0.3)
    parser.add_argument("--tag", type=str, default="trained_baselines")
    args = parser.parse_args()
    train_and_evaluate(
        args.repo,
        args.labels,
        args.out,
        args.model_dir,
        test_size=args.test_size,
        run_tag=args.tag,
    )