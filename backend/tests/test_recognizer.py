"""Tests for CNN classifier inference on synthetic and sheet-extracted marks."""

from __future__ import annotations

import random
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.recognizer import CNNMarkRecognizer  # noqa: E402
from ml.synthetic_data import generate_cell_sample  # noqa: E402


def test_cnn_inference_accuracy_on_clear_samples():
    weights = PROJECT_ROOT / "ml" / "weights" / "mark_cnn.pt"
    assert weights.exists(), "Train CNN weights before running recognizer tests"

    recognizer = CNNMarkRecognizer(weights)
    rng = random.Random(2026)

    samples = []
    expected = []
    for label in ("P", "AB", "BLANK", "UNCLEAR"):
        for _ in range(25):
            samples.append(generate_cell_sample(label, rng))
            expected.append(label)

    preds = recognizer.predict_batch(samples)
    assert len(preds) == 100
    correct = sum(1 for p, y in zip(preds, expected) if p.label == y)
    assert correct >= 88, f"Expected >=88/100 accuracy, got {correct}/100"
    assert all(0.0 <= p.confidence <= 1.0 for p in preds)
