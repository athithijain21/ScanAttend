"""Mark recognition module with PyTorch CNN default and optional TrOCR/Tesseract fallbacks."""

from __future__ import annotations

import logging
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import torch

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.model import CLASSES, INPUT_SIZE, MarkClassifierCNN  # noqa: E402


logger = logging.getLogger(__name__)


@dataclass
class PredictionResult:
    label: str  # P | AB | BLANK | UNCLEAR
    confidence: float
    probabilities: dict[str, float]


@dataclass
class FlagDecision:
    status: str  # P | AB | FLAGGED
    source: str  # auto | verified | manual
    flagged_reason: str | None


def evaluate_flagging(
    prediction: PredictionResult,
    *,
    confidence_threshold: float = 0.85,
    match_mismatch: bool = False,
    student_found: bool = True,
) -> FlagDecision:
    """
    Decide whether a predicted mark is clear enough to auto-record or must be flagged
    for faculty verification. Never guesses on low confidence.
    """
    if not student_found or match_mismatch:
        return FlagDecision(status="FLAGGED", source="auto", flagged_reason="roster_mismatch")

    if prediction.label == "BLANK":
        return FlagDecision(status="FLAGGED", source="auto", flagged_reason="blank_cell")

    if prediction.label == "UNCLEAR":
        return FlagDecision(status="FLAGGED", source="auto", flagged_reason="unclear_or_overwritten")

    if prediction.confidence < confidence_threshold:
        return FlagDecision(status="FLAGGED", source="auto", flagged_reason="low_confidence")

    if prediction.label in ("P", "AB"):
        return FlagDecision(status=prediction.label, source="auto", flagged_reason=None)

    return FlagDecision(status="FLAGGED", source="auto", flagged_reason="unknown_label")


class MarkRecognizer(ABC):
    """Unified interface for mark recognition backends."""

    @abstractmethod
    def predict_batch(self, crops: list[np.ndarray]) -> list[PredictionResult]:
        """Classify a batch of cropped cell images."""


def _preprocess_crop_for_cnn(crop: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    # Light adaptive cleanup if background is dark/uneven, preserving stroke greyscale
    resized = cv2.resize(gray, (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_AREA)
    return (255.0 - resized.astype(np.float32)) / 255.0


class CNNMarkRecognizer(MarkRecognizer):
    """Fast CPU PyTorch CNN classifier over {P, AB, BLANK, UNCLEAR}."""

    def __init__(self, weights_path: Path) -> None:
        self.weights_path = weights_path
        self.device = torch.device("cpu")
        self.model = MarkClassifierCNN(num_classes=len(CLASSES)).to(self.device)
        if weights_path.exists():
            payload = torch.load(weights_path, map_location=self.device, weights_only=True)
            state_dict = payload["state_dict"] if isinstance(payload, dict) and "state_dict" in payload else payload
            self.model.load_state_dict(state_dict)
        else:
            logger.warning("CNN weights not found at %s; using uninitialized weights.", weights_path)
        self.model.eval()

    def predict_batch(self, crops: list[np.ndarray]) -> list[PredictionResult]:
        if not crops:
            return []
        tensors = np.stack([_preprocess_crop_for_cnn(c) for c in crops], axis=0)
        batch = torch.from_numpy(tensors).unsqueeze(1).to(self.device)

        with torch.no_grad():
            logits = self.model(batch)
            probs = torch.softmax(logits, dim=1).cpu().numpy()

        results: list[PredictionResult] = []
        for row_probs in probs:
            best_idx = int(np.argmax(row_probs))
            label = CLASSES[best_idx]
            conf = float(row_probs[best_idx])
            prob_map = {cls_name: round(float(row_probs[i]), 4) for i, cls_name in enumerate(CLASSES)}
            results.append(PredictionResult(label=label, confidence=round(conf, 4), probabilities=prob_map))
        return results


class TesseractMarkRecognizer(MarkRecognizer):
    """Optional Tesseract OCR fallback implementing the same MarkRecognizer interface."""

    def predict_batch(self, crops: list[np.ndarray]) -> list[PredictionResult]:
        try:
            import pytesseract  # type: ignore
        except ImportError as exc:
            raise RuntimeError("pytesseract is not installed for Tesseract fallback") from exc

        results: list[PredictionResult] = []
        for crop in crops:
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
            _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            text = pytesseract.image_to_string(thresh, config="--psm 7 -c tessedit_char_whitelist=PABab").strip().upper()
            if not text:
                # Check if truly blank or scribbled
                ink_ratio = float(np.mean(thresh < 180))
                if ink_ratio < 0.02:
                    results.append(PredictionResult("BLANK", 0.90, {"P": 0.03, "AB": 0.03, "BLANK": 0.90, "UNCLEAR": 0.04}))
                else:
                    results.append(PredictionResult("UNCLEAR", 0.45, {"P": 0.25, "AB": 0.20, "BLANK": 0.10, "UNCLEAR": 0.45}))
            elif text == "P":
                results.append(PredictionResult("P", 0.88, {"P": 0.88, "AB": 0.04, "BLANK": 0.02, "UNCLEAR": 0.06}))
            elif text in ("AB", "A B"):
                results.append(PredictionResult("AB", 0.88, {"P": 0.04, "AB": 0.88, "BLANK": 0.02, "UNCLEAR": 0.06}))
            else:
                results.append(PredictionResult("UNCLEAR", 0.50, {"P": 0.25, "AB": 0.25, "BLANK": 0.0, "UNCLEAR": 0.50}))
        return results


class TrOCRMarkRecognizer(MarkRecognizer):
    """Optional HuggingFace TrOCR handwriting fallback behind the MarkRecognizer interface."""

    def __init__(self, model_name: str = "microsoft/trocr-small-handwritten") -> None:
        from PIL import Image
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        self._pil_image = Image
        self.processor = TrOCRProcessor.from_pretrained(model_name)
        self.model = VisionEncoderDecoderModel.from_pretrained(model_name)
        self.model.eval()

    def predict_batch(self, crops: list[np.ndarray]) -> list[PredictionResult]:
        if not crops:
            return []
        pil_images = []
        for crop in crops:
            rgb = cv2.cvtColor(crop, cv2.COLOR_GRAY2RGB) if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            pil_images.append(self._pil_image.fromarray(rgb))

        pixel_values = self.processor(images=pil_images, return_tensors="pt").pixel_values
        with torch.no_grad():
            generated_ids = self.model.generate(pixel_values, max_new_tokens=6)
        texts = self.processor.batch_decode(generated_ids, skip_special_tokens=True)

        results: list[PredictionResult] = []
        for raw_txt, crop in zip(texts, crops):
            cleaned = "".join(ch for ch in raw_txt.upper() if ch.isalpha())
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
            ink_ratio = float(np.mean(gray < 170))
            if ink_ratio < 0.015:
                results.append(PredictionResult("BLANK", 0.90, {"P": 0.03, "AB": 0.03, "BLANK": 0.90, "UNCLEAR": 0.04}))
            elif cleaned == "P":
                results.append(PredictionResult("P", 0.89, {"P": 0.89, "AB": 0.04, "BLANK": 0.01, "UNCLEAR": 0.06}))
            elif cleaned == "AB":
                results.append(PredictionResult("AB", 0.89, {"P": 0.04, "AB": 0.89, "BLANK": 0.01, "UNCLEAR": 0.06}))
            else:
                results.append(PredictionResult("UNCLEAR", 0.52, {"P": 0.24, "AB": 0.24, "BLANK": 0.0, "UNCLEAR": 0.52}))
        return results


_RECOGNIZER_CACHE: dict[tuple[str, str], MarkRecognizer] = {}


def get_recognizer(backend: str = "cnn", weights_path: Path | None = None) -> MarkRecognizer:
    """Return a cached recognizer instance for the requested backend."""
    resolved_weights = weights_path or (PROJECT_ROOT / "ml" / "weights" / "mark_cnn.pt")
    key = (backend.lower(), str(resolved_weights))
    if key not in _RECOGNIZER_CACHE:
        if backend.lower() == "tesseract":
            _RECOGNIZER_CACHE[key] = TesseractMarkRecognizer()
        elif backend.lower() == "trocr":
            _RECOGNIZER_CACHE[key] = TrOCRMarkRecognizer()
        else:
            _RECOGNIZER_CACHE[key] = CNNMarkRecognizer(resolved_weights)
    return _RECOGNIZER_CACHE[key]
