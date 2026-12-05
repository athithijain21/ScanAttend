"""Synthetic cell image generator for {P, AB, BLANK, UNCLEAR} attendance marks."""

from __future__ import annotations

import math
import random
from pathlib import Path

import cv2
import numpy as np

from ml.model import CLASSES, INPUT_SIZE


def _jitter_pt(x: float, y: float, rng: random.Random, amp: float = 2.0) -> tuple[int, int]:
    return int(round(x + rng.uniform(-amp, amp))), int(round(y + rng.uniform(-amp, amp)))


def _draw_handwritten_p(canvas: np.ndarray, rng: random.Random, cx: float, cy: float, scale: float) -> None:
    thickness = rng.choice([2, 3, 4])
    ink = rng.randint(15, 85)
    h = 34 * scale
    w = 20 * scale
    x0 = cx - w * 0.4
    top = cy - h * 0.5
    bot = cy + h * 0.5
    mid = cy + h * 0.03

    # Vertical stem (slightly slanted)
    slant = rng.uniform(-4.0, 4.0)
    p_top = _jitter_pt(x0 + slant * 0.5, top, rng, 1.5)
    p_bot = _jitter_pt(x0 - slant * 0.5, bot, rng, 1.5)
    cv2.line(canvas, p_top, p_bot, ink, thickness, cv2.LINE_AA)

    # Loop of P (either smooth arc or slightly open/handwritten polygon)
    pts = []
    num_arc = 10
    rx = w * rng.uniform(0.75, 1.05)
    ry = (mid - top) * 0.5
    loop_cy = (top + mid) * 0.5
    for i in range(num_arc + 1):
        theta = -math.pi / 2 + (math.pi * i / num_arc)
        px = x0 + slant * 0.2 + rx * math.cos(theta)
        py = loop_cy + ry * math.sin(theta)
        pts.append(_jitter_pt(px, py, rng, 1.2))
    pts.insert(0, _jitter_pt(x0 + slant * 0.4, top, rng, 1.2))
    pts.append(_jitter_pt(x0, mid, rng, 1.2))
    cv2.polylines(canvas, [np.array(pts, dtype=np.int32)], False, ink, thickness, cv2.LINE_AA)


def _draw_handwritten_a(
    canvas: np.ndarray, rng: random.Random, cx: float, cy: float, scale: float, ink: int, thickness: int
) -> None:
    h = 30 * scale
    w = 18 * scale
    top = (cx + rng.uniform(-2, 2), cy - h * 0.5)
    bl = (cx - w * 0.5, cy + h * 0.5)
    br = (cx + w * 0.5, cy + h * 0.5)

    p_top = _jitter_pt(*top, rng, 1.2)
    p_bl = _jitter_pt(*bl, rng, 1.2)
    p_br = _jitter_pt(*br, rng, 1.2)
    cv2.line(canvas, p_top, p_bl, ink, thickness, cv2.LINE_AA)
    cv2.line(canvas, p_top, p_br, ink, thickness, cv2.LINE_AA)

    cross_y = cy + h * rng.uniform(0.05, 0.22)
    c_left = _jitter_pt(cx - w * 0.35, cross_y, rng, 1.0)
    c_right = _jitter_pt(cx + w * 0.38, cross_y, rng, 1.0)
    cv2.line(canvas, c_left, c_right, ink, thickness, cv2.LINE_AA)


def _draw_handwritten_b(
    canvas: np.ndarray, rng: random.Random, cx: float, cy: float, scale: float, ink: int, thickness: int
) -> None:
    h = 30 * scale
    w = 16 * scale
    x0 = cx - w * 0.4
    top = cy - h * 0.5
    mid = cy + rng.uniform(-2, 2)
    bot = cy + h * 0.5

    cv2.line(
        canvas,
        _jitter_pt(x0, top, rng, 1.0),
        _jitter_pt(x0, bot, rng, 1.0),
        ink,
        thickness,
        cv2.LINE_AA,
    )

    # Upper and lower loops of B
    for y_start, y_end in ((top, mid), (mid, bot)):
        ry = (y_end - y_start) * 0.5
        ly = (y_start + y_end) * 0.5
        rx = w * rng.uniform(0.65, 0.95)
        pts = [_jitter_pt(x0, y_start, rng, 1.0)]
        for i in range(9):
            theta = -math.pi / 2 + (math.pi * i / 8)
            pts.append(_jitter_pt(x0 + rx * math.cos(theta), ly + ry * math.sin(theta), rng, 1.0))
        pts.append(_jitter_pt(x0, y_end, rng, 1.0))
        cv2.polylines(canvas, [np.array(pts, dtype=np.int32)], False, ink, thickness, cv2.LINE_AA)


def _draw_handwritten_ab(canvas: np.ndarray, rng: random.Random, cx: float, cy: float, scale: float) -> None:
    thickness = rng.choice([2, 3])
    ink = rng.randint(15, 85)
    spacing = rng.uniform(11.0, 16.0) * scale
    _draw_handwritten_a(canvas, rng, cx - spacing * 0.65, cy + rng.uniform(-2, 2), scale, ink, thickness)
    _draw_handwritten_b(canvas, rng, cx + spacing * 0.70, cy + rng.uniform(-2, 2), scale, ink, thickness)


def _apply_paper_augmentations(canvas: np.ndarray, rng: random.Random, add_faint_border: bool = True) -> np.ndarray:
    h, w = canvas.shape

    # Random rotation around center
    angle = rng.uniform(-14.0, 14.0)
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    canvas = cv2.warpAffine(canvas, mat, (w, h), borderValue=245)

    # Lighting / shadow gradient
    grad_dir = rng.choice(["x", "y", "diag", "none"])
    if grad_dir != "none":
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        if grad_dir == "x":
            grad = (xx / w - 0.5) * rng.uniform(-35, 35)
        elif grad_dir == "y":
            grad = (yy / h - 0.5) * rng.uniform(-35, 35)
        else:
            grad = ((xx / w + yy / h) - 1.0) * rng.uniform(-30, 30)
        canvas = np.clip(canvas.astype(np.float32) + grad, 0, 255).astype(np.uint8)

    # Occasional faint border remnant near edge
    if add_faint_border and rng.random() < 0.35:
        border_ink = rng.randint(140, 200)
        if rng.random() < 0.5:
            cv2.line(canvas, (0, rng.randint(0, 2)), (w - 1, rng.randint(0, 2)), border_ink, 1)
        if rng.random() < 0.5:
            cv2.line(canvas, (rng.randint(0, 2), 0), (rng.randint(0, 2), h - 1), border_ink, 1)

    # Gaussian blur and paper grain noise
    if rng.random() < 0.6:
        k = rng.choice([3, 3, 5])
        canvas = cv2.GaussianBlur(canvas, (k, k), rng.uniform(0.3, 1.1))

    noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0.0, rng.uniform(2.0, 8.0), canvas.shape)
    canvas = np.clip(canvas.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    return cv2.resize(canvas, (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_AREA)


def generate_cell_sample(label: str, rng: random.Random) -> np.ndarray:
    """Generate one synthetic 64x64 grayscale cell image for the given class."""
    size = 96
    bg = rng.randint(232, 253)
    canvas = np.full((size, size), bg, dtype=np.uint8)

    cx = size * 0.5 + rng.uniform(-10.0, 10.0)
    cy = size * 0.5 + rng.uniform(-8.0, 8.0)
    scale = rng.uniform(0.75, 1.22)

    if label == "P":
        if rng.random() < 0.72:
            _draw_handwritten_p(canvas, rng, cx, cy, scale)
        else:
            font = rng.choice([cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_SCRIPT_SIMPLEX])
            cv2.putText(
                canvas,
                rng.choice(["P", "p"]),
                (int(cx - 14 * scale), int(cy + 14 * scale)),
                font,
                1.25 * scale,
                rng.randint(20, 80),
                rng.choice([2, 3]),
                cv2.LINE_AA,
            )
    elif label == "AB":
        if rng.random() < 0.72:
            _draw_handwritten_ab(canvas, rng, cx, cy, scale * 0.92)
        else:
            font = rng.choice([cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_SCRIPT_SIMPLEX])
            txt = rng.choice(["AB", "Ab", "A B"])
            cv2.putText(
                canvas,
                txt,
                (int(cx - 26 * scale), int(cy + 12 * scale)),
                font,
                0.95 * scale,
                rng.randint(20, 80),
                rng.choice([2, 3]),
                cv2.LINE_AA,
            )
    elif label == "BLANK":
        # Tiny accidental pen speck or nothing at all
        if rng.random() < 0.20:
            cv2.circle(
                canvas,
                (rng.randint(15, size - 15), rng.randint(15, size - 15)),
                rng.randint(1, 2),
                rng.randint(130, 190),
                -1,
            )
    elif label == "UNCLEAR":
        mode = rng.choice(["strike_p_ab", "overwrite", "scribble", "partial_cut"])
        if mode == "strike_p_ab":
            _draw_handwritten_p(canvas, rng, cx - 8, cy, scale * 0.85)
            cv2.line(canvas, (12, int(cy - 10)), (size - 12, int(cy + 10)), rng.randint(20, 70), 3, cv2.LINE_AA)
            cv2.line(canvas, (12, int(cy + 8)), (size - 12, int(cy - 8)), rng.randint(20, 70), 2, cv2.LINE_AA)
            _draw_handwritten_ab(canvas, rng, cx + 10, cy + 4, scale * 0.75)
        elif mode == "overwrite":
            _draw_handwritten_p(canvas, rng, cx, cy, scale)
            _draw_handwritten_ab(canvas, rng, cx, cy, scale * 0.9)
        elif mode == "scribble":
            pts = [
                (rng.randint(14, size - 14), rng.randint(14, size - 14))
                for _ in range(rng.randint(7, 14))
            ]
            cv2.polylines(
                canvas,
                [np.array(pts, dtype=np.int32)],
                False,
                rng.randint(20, 80),
                rng.choice([2, 3, 4]),
                cv2.LINE_AA,
            )
        else:
            # Ambiguous half-mark or heavy smudge
            _draw_handwritten_p(canvas, rng, size - 8, cy, scale)
            cv2.ellipse(
                canvas,
                (int(cx), int(cy)),
                (rng.randint(8, 18), rng.randint(6, 14)),
                rng.randint(0, 180),
                0,
                360,
                rng.randint(80, 140),
                -1,
            )
    else:
        raise ValueError(f"Unknown label: {label}")

    return _apply_paper_augmentations(canvas, rng)


def generate_dataset(
    samples_per_class: int = 800,
    seed: int = 42,
    output_dir: Path | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Generate balanced synthetic dataset `(images [N, 64, 64], labels [N])`.
    Optionally writes PNG samples to `output_dir` for inspection.
    """
    rng = random.Random(seed)
    images: list[np.ndarray] = []
    labels: list[int] = []

    for class_idx, label in enumerate(CLASSES):
        if output_dir is not None:
            (output_dir / label).mkdir(parents=True, exist_ok=True)
        for i in range(samples_per_class):
            img = generate_cell_sample(label, rng)
            images.append(img)
            labels.append(class_idx)
            if output_dir is not None and i < 20:
                cv2.imwrite(str(output_dir / label / f"{label}_{i:04d}.png"), img)

    x_arr = np.stack(images, axis=0)
    y_arr = np.array(labels, dtype=np.int64)
    perm = np.random.default_rng(seed).permutation(len(y_arr))
    return x_arr[perm], y_arr[perm]
