"""Programmatic attendance sheet generator for seeding, demo, and CV pipeline tests."""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ml.synthetic_data import (
    _draw_handwritten_ab,
    _draw_handwritten_p,
)


@dataclass
class SheetRowSpec:
    sl_no: int
    name: str
    usn: str
    mark_label: str  # P | AB | BLANK | UNCLEAR


def render_attendance_sheet(
    rows: list[SheetRowSpec],
    *,
    title: str = "CONTINUOUS EVALUATION ATTENDANCE SHEET",
    subtitle: str = "4th Sem CSBS - A | 24CB401 Software Engineering | Date: 2026-12-05",
    seed: int = 42,
    skew_deg: float = 0.0,
    add_shadow: bool = False,
    multi_date_cols: int = 1,
    output_path: Path | None = None,
) -> np.ndarray:
    """
    Render a realistic printed attendance sheet table (`Sl. No. | Name | USN | Mark...`)
    with handwritten marks and optional camera-style skew/shadows.
    """
    rng = random.Random(seed)
    num_rows = len(rows)
    row_h = 44
    header_h = 110
    table_header_h = 46
    margin_x = 60
    margin_bottom = 60

    col_widths = [85, 360, 210] + [135] * multi_date_cols
    table_w = sum(col_widths)
    img_w = table_w + margin_x * 2
    img_h = header_h + table_header_h + num_rows * row_h + margin_bottom

    canvas = np.full((img_h, img_w, 3), 248, dtype=np.uint8)

    # Header text
    cv2.putText(canvas, title, (margin_x, 48), cv2.FONT_HERSHEY_DUPLEX, 0.85, (20, 25, 35), 2, cv2.LINE_AA)
    cv2.putText(canvas, subtitle, (margin_x, 82), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (55, 65, 80), 1, cv2.LINE_AA)

    x_edges = [margin_x]
    for cw in col_widths:
        x_edges.append(x_edges[-1] + cw)

    y_top = header_h
    y_edges = [y_top, y_top + table_header_h]
    for r in range(num_rows):
        y_edges.append(y_edges[-1] + row_h)

    # Draw grid lines
    line_color = (35, 35, 40)
    for y in y_edges:
        cv2.line(canvas, (x_edges[0], y), (x_edges[-1], y), line_color, 2)
    for x in x_edges:
        cv2.line(canvas, (x, y_edges[0]), (x, y_edges[-1]), line_color, 2)

    # Column headers
    headers = ["Sl. No.", "Name", "USN"] + (["Mark"] if multi_date_cols == 1 else [f"D{i+1}" for i in range(multi_date_cols)])
    for c_idx, h_text in enumerate(headers):
        tx = x_edges[c_idx] + 12
        ty = y_top + 30
        cv2.putText(canvas, h_text, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (20, 25, 35), 2, cv2.LINE_AA)

    # Rows + handwritten mark in the last column
    for idx, row in enumerate(rows):
        y1, y2 = y_edges[idx + 1], y_edges[idx + 2]
        text_y = y2 - 14

        cv2.putText(canvas, str(row.sl_no), (x_edges[0] + 18, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (25, 25, 30), 1, cv2.LINE_AA)
        cv2.putText(canvas, row.name[:26], (x_edges[1] + 10, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (25, 25, 30), 1, cv2.LINE_AA)
        cv2.putText(canvas, row.usn, (x_edges[2] + 12, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (25, 25, 30), 1, cv2.LINE_AA)

        # Previous date columns if multi_date_cols > 1
        for prev_col in range(3, len(col_widths) - 1):
            _draw_mark_in_cell(
                canvas,
                x_edges[prev_col],
                y1,
                x_edges[prev_col + 1],
                y2,
                rng.choice(["P", "P", "P", "AB"]),
                rng,
            )

        # Active rightmost mark column
        _draw_mark_in_cell(
            canvas,
            x_edges[-2],
            y1,
            x_edges[-1],
            y2,
            row.mark_label,
            rng,
        )

    # Optional uneven lighting shadow + camera tilt
    if add_shadow:
        yy, xx = np.mgrid[0:img_h, 0:img_w].astype(np.float32)
        shadow = 1.0 - 0.28 * np.clip((xx / img_w) * 0.7 + (yy / img_h) * 0.5, 0, 1)
        canvas = np.clip(canvas.astype(np.float32) * shadow[:, :, None], 0, 255).astype(np.uint8)

    if abs(skew_deg) > 0.1:
        # Place onto slightly larger dark desk background so perspective/deskew can also be tested
        pad = 40
        desk = np.full((img_h + pad * 2, img_w + pad * 2, 3), 235, dtype=np.uint8)
        desk[pad : pad + img_h, pad : pad + img_w] = canvas
        mat = cv2.getRotationMatrix2D((desk.shape[1] / 2.0, desk.shape[0] / 2.0), skew_deg, 1.0)
        canvas = cv2.warpAffine(desk, mat, (desk.shape[1], desk.shape[0]), borderValue=(220, 220, 220))

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), canvas)

    return canvas


def _draw_mark_in_cell(
    canvas: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    label: str,
    rng: random.Random,
) -> None:
    cw = x2 - x1
    ch = y2 - y1
    patch = np.full((96, 96), 248, dtype=np.uint8)
    cx = 48.0 + rng.uniform(-6.0, 6.0)
    cy = 48.0 + rng.uniform(-4.0, 4.0)

    if label == "P":
        _draw_handwritten_p(patch, rng, cx, cy, rng.uniform(0.85, 1.05))
    elif label == "AB":
        _draw_handwritten_ab(patch, rng, cx, cy, rng.uniform(0.82, 1.00))
    elif label == "BLANK":
        pass
    elif label == "UNCLEAR":
        _draw_handwritten_p(patch, rng, cx - 6, cy, 0.85)
        cv2.line(patch, (14, 34), (82, 62), 35, 3, cv2.LINE_AA)
        _draw_handwritten_ab(patch, rng, cx + 8, cy + 4, 0.78)

    # Paste dark ink strokes onto cell ROI
    inner_w = max(8, cw - 12)
    inner_h = max(8, ch - 8)
    resized = cv2.resize(patch, (inner_w, inner_h), interpolation=cv2.INTER_AREA)
    roi = canvas[y1 + 4 : y1 + 4 + inner_h, x1 + 6 : x1 + 6 + inner_w]
    ink_mask = resized < 215
    for c in range(3):
        channel = roi[:, :, c]
        channel[ink_mask] = np.minimum(channel[ink_mask], resized[ink_mask])
