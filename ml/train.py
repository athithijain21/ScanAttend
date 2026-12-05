"""Train MarkClassifierCNN on synthetic data and optional real verified cell crops."""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

from ml.model import CLASSES, INPUT_SIZE, MarkClassifierCNN
from ml.synthetic_data import generate_dataset


def load_real_crops(real_dir: Path) -> tuple[np.ndarray, np.ndarray]:
    """Load real labeled PNG/JPG crops from `<real_dir>/<CLASS>/*.png`."""
    images: list[np.ndarray] = []
    labels: list[int] = []
    if not real_dir.exists():
        return np.empty((0, INPUT_SIZE, INPUT_SIZE), dtype=np.uint8), np.empty((0,), dtype=np.int64)

    for class_idx, label in enumerate(CLASSES):
        class_dir = real_dir / label
        if not class_dir.exists():
            continue
        for img_path in class_dir.glob("*.png"):
            img = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
            if img is None:
                continue
            resized = cv2.resize(img, (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_AREA)
            images.append(resized)
            labels.append(class_idx)

    if not images:
        return np.empty((0, INPUT_SIZE, INPUT_SIZE), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(images, axis=0), np.array(labels, dtype=np.int64)


def to_tensor_dataset(x: np.ndarray, y: np.ndarray) -> TensorDataset:
    # Normalize to [0, 1] inverted ink signal (ink=1, paper=0) centered around 0
    x_norm = (255.0 - x.astype(np.float32)) / 255.0
    x_tensor = torch.from_numpy(x_norm).unsqueeze(1)
    y_tensor = torch.from_numpy(y.astype(np.int64))
    return TensorDataset(x_tensor, y_tensor)


def train_model(
    *,
    samples_per_class: int = 800,
    epochs: int = 12,
    batch_size: int = 64,
    lr: float = 1e-3,
    weights_path: Path = Path(__file__).resolve().parent / "weights" / "mark_cnn.pt",
    real_data_dir: Path | None = None,
    fine_tune: bool = False,
    seed: int = 42,
) -> dict[str, float]:
    """Train or fine-tune MarkClassifierCNN and save weights."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    x_syn, y_syn = generate_dataset(samples_per_class=samples_per_class, seed=seed)
    split = int(len(x_syn) * 0.85)
    x_train, y_train = x_syn[:split], y_syn[:split]
    x_val, y_val = x_syn[split:], y_syn[split:]

    if real_data_dir is not None:
        x_real, y_real = load_real_crops(real_data_dir)
        if len(x_real) > 0:
            # Oversample real verified cells slightly so they meaningfully adapt the model
            repeat = max(1, min(8, len(x_train) // max(1, len(x_real) * 2)))
            x_train = np.concatenate([x_train, np.repeat(x_real, repeat, axis=0)], axis=0)
            y_train = np.concatenate([y_train, np.repeat(y_real, repeat, axis=0)], axis=0)

    train_loader = DataLoader(to_tensor_dataset(x_train, y_train), batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(to_tensor_dataset(x_val, y_val), batch_size=batch_size, shuffle=False)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = MarkClassifierCNN(num_classes=len(CLASSES)).to(device)
    if fine_tune and weights_path.exists():
        state = torch.load(weights_path, map_location=device, weights_only=True)
        model.load_state_dict(state["state_dict"] if "state_dict" in state else state)

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    criterion = nn.CrossEntropyLoss()

    best_val_acc = 0.0
    best_state = None

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for bx, by in train_loader:
            bx, by = bx.to(device), by.to(device)
            optimizer.zero_grad()
            logits = model(bx)
            loss = criterion(logits, by)
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * bx.size(0)
        scheduler.step()

        model.eval()
        correct = 0
        total = 0
        with torch.no_grad():
            for bx, by in val_loader:
                bx, by = bx.to(device), by.to(device)
                preds = model(bx).argmax(dim=1)
                correct += int((preds == by).sum().item())
                total += int(by.size(0))

        val_acc = correct / max(1, total)
        avg_loss = total_loss / max(1, len(x_train))
        print(f"Epoch {epoch:02d}/{epochs} | loss={avg_loss:.4f} | val_acc={val_acc:.4f}")
        if val_acc >= best_val_acc:
            best_val_acc = val_acc
            best_state = {k: v.cpu() for k, v in model.state_dict().items()}

    weights_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"classes": CLASSES, "input_size": INPUT_SIZE, "state_dict": best_state or model.state_dict()},
        weights_path,
    )
    print(f"Saved weights to {weights_path} (best_val_acc={best_val_acc:.4f})")
    return {"best_val_acc": best_val_acc}


def main() -> None:
    parser = argparse.ArgumentParser(description="Train ScanAttend mark CNN")
    parser.add_argument("--samples-per-class", type=int, default=800)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--real-data-dir", type=Path, default=None)
    parser.add_argument("--fine-tune", action="store_true")
    parser.add_argument(
        "--weights-path",
        type=Path,
        default=Path(__file__).resolve().parent / "weights" / "mark_cnn.pt",
    )
    args = parser.parse_args()
    train_model(
        samples_per_class=args.samples_per_class,
        epochs=args.epochs,
        lr=args.lr,
        weights_path=args.weights_path,
        real_data_dir=args.real_data_dir,
        fine_tune=args.fine_tune,
    )


if __name__ == "__main__":
    main()
