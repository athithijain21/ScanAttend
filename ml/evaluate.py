"""Evaluate MarkClassifierCNN on a held-out dataset: accuracy, flag rate, confusion matrix."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from ml.model import CLASSES, INPUT_SIZE, MarkClassifierCNN
from ml.synthetic_data import generate_dataset
from ml.train import load_real_crops, to_tensor_dataset


def evaluate_model(
    *,
    weights_path: Path = Path(__file__).resolve().parent / "weights" / "mark_cnn.pt",
    samples_per_class: int = 250,
    confidence_threshold: float = 0.85,
    real_data_dir: Path | None = None,
    seed: int = 999,
) -> dict:
    device = torch.device("cpu")
    model = MarkClassifierCNN(num_classes=len(CLASSES)).to(device)
    payload = torch.load(weights_path, map_location=device, weights_only=True)
    model.load_state_dict(payload["state_dict"] if "state_dict" in payload else payload)
    model.eval()

    if real_data_dir is not None and real_data_dir.exists():
        x_test, y_test = load_real_crops(real_data_dir)
    else:
        x_test, y_test = generate_dataset(samples_per_class=samples_per_class, seed=seed)

    ds = to_tensor_dataset(x_test, y_test)
    all_preds: list[int] = []
    all_confs: list[float] = []

    with torch.no_grad():
        for i in range(0, len(ds), 128):
            bx = ds.tensors[0][i : i + 128].to(device)
            probs = torch.softmax(model(bx), dim=1)
            confs, preds = probs.max(dim=1)
            all_preds.extend(preds.cpu().tolist())
            all_confs.extend(confs.cpu().tolist())

    y_pred = np.array(all_preds, dtype=np.int64)
    confs_arr = np.array(all_confs, dtype=np.float32)

    acc = float(accuracy_score(y_test, y_pred))
    cm = confusion_matrix(y_test, y_pred, labels=list(range(len(CLASSES))))

    # Flagged = predicted BLANK/UNCLEAR or confidence below threshold
    blank_idx = CLASSES.index("BLANK")
    unclear_idx = CLASSES.index("UNCLEAR")
    flagged_mask = (confs_arr < confidence_threshold) | (y_pred == blank_idx) | (y_pred == unclear_idx)
    flag_rate = float(np.mean(flagged_mask))

    # Accuracy among auto-accepted (unflagged) P/AB predictions
    auto_mask = ~flagged_mask
    auto_acc = float(accuracy_score(y_test[auto_mask], y_pred[auto_mask])) if np.any(auto_mask) else 1.0

    print(f"Held-out samples: {len(y_test)}")
    print(f"Overall 4-class accuracy: {acc:.4f}")
    print(f"Flag rate (@threshold={confidence_threshold:.2f}): {flag_rate:.4f}")
    print(f"Auto-accepted P/AB accuracy: {auto_acc:.4f}")
    print("\nConfusion Matrix (rows=true, cols=pred):")
    header = "        " + " ".join(f"{c:>8}" for c in CLASSES)
    print(header)
    for idx, label in enumerate(CLASSES):
        row_str = " ".join(f"{cm[idx, j]:>8d}" for j in range(len(CLASSES)))
        print(f"{label:<8}{row_str}")
    print("\nClassification Report:")
    print(classification_report(y_test, y_pred, target_names=list(CLASSES), zero_division=0))

    return {
        "samples": len(y_test),
        "accuracy": acc,
        "flag_rate": flag_rate,
        "auto_accepted_accuracy": auto_acc,
        "confusion_matrix": cm.tolist(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate ScanAttend mark CNN")
    parser.add_argument(
        "--weights-path",
        type=Path,
        default=Path(__file__).resolve().parent / "weights" / "mark_cnn.pt",
    )
    parser.add_argument("--samples-per-class", type=int, default=250)
    parser.add_argument("--threshold", type=float, default=0.85)
    parser.add_argument("--real-data-dir", type=Path, default=None)
    args = parser.parse_args()
    evaluate_model(
        weights_path=args.weights_path,
        samples_per_class=args.samples_per_class,
        confidence_threshold=args.threshold,
        real_data_dir=args.real_data_dir,
    )


if __name__ == "__main__":
    main()
