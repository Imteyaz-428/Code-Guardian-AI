from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

LABELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]


def compute_classification_metrics(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    y_prob_risky: Sequence[float] | None = None,
    labels: list[str] = LABELS,
) -> dict:
    """Compute multiclass (weighted/macro) and optional binary ROC-AUC metrics."""
    acc = accuracy_score(y_true, y_pred)
    prec_macro = precision_score(y_true, y_pred, labels=labels, average="macro", zero_division=0)
    rec_macro = recall_score(y_true, y_pred, labels=labels, average="macro", zero_division=0)
    f1_macro = f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0)

    prec_weighted = precision_score(y_true, y_pred, labels=labels, average="weighted", zero_division=0)
    rec_weighted = recall_score(y_true, y_pred, labels=labels, average="weighted", zero_division=0)
    f1_weighted = f1_score(y_true, y_pred, labels=labels, average="weighted", zero_division=0)

    # Binary view: LOW = 0 (safe), MEDIUM/HIGH/CRITICAL = 1 (risky)
    y_true_bin = [0 if y == "LOW" else 1 for y in y_true]
    y_pred_bin = [0 if y == "LOW" else 1 for y in y_pred]
    auc = None
    if y_prob_risky is not None and len(set(y_true_bin)) == 2:
        auc = round(float(roc_auc_score(y_true_bin, y_prob_risky)), 4)

    return {
        "accuracy": round(float(acc), 4),
        "macro": {
            "precision": round(float(prec_macro), 4),
            "recall": round(float(rec_macro), 4),
            "f1": round(float(f1_macro), 4),
        },
        "weighted": {
            "precision": round(float(prec_weighted), 4),
            "recall": round(float(rec_weighted), 4),
            "f1": round(float(f1_weighted), 4),
        },
        "binary_safe_vs_risky": {
            "accuracy": round(float(accuracy_score(y_true_bin, y_pred_bin)), 4),
            "precision": round(float(precision_score(y_true_bin, y_pred_bin, zero_division=0)), 4),
            "recall": round(float(recall_score(y_true_bin, y_pred_bin, zero_division=0)), 4),
            "f1": round(float(f1_score(y_true_bin, y_pred_bin, zero_division=0)), 4),
            "roc_auc": auc,
        },
        "classification_report": classification_report(
            y_true, y_pred, labels=labels, zero_division=0
        ),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def save_confusion_matrix_png(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    output_path: Path,
    title: str = "Confusion Matrix",
    labels: list[str] = LABELS,
) -> None:
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks(np.arange(len(labels)))
    ax.set_yticks(np.arange(len(labels)))
    ax.set_xticklabels(labels)
    ax.set_yticklabels(labels)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title(title)

    thresh = cm.max() / 2.0 if cm.size else 0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j, i, str(cm[i, j]),
                ha="center", va="center",
                color="white" if cm[i, j] > thresh else "black",
            )

    fig.colorbar(im, ax=ax)
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def save_results(results: dict, output_dir: Path, name: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{name}_metrics.json"
    txt_path = output_dir / f"{name}_report.txt"

    json_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    txt_path.write_text(results["classification_report"], encoding="utf-8")