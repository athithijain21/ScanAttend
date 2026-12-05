"""Tests for image preprocessing, quality scoring, table grid detection, and CPU latency."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np

# Ensure project root is importable for `ml`
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.cv_pipeline import extract_sheet_cells  # noqa: E402
from ml.sheet_generator import SheetRowSpec, render_attendance_sheet  # noqa: E402


def _encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_rejects_blurry_and_dark_images():
    # Severely dark image
    dark = np.full((600, 800, 3), 15, dtype=np.uint8)
    res_dark = extract_sheet_cells(_encode_png(dark))
    assert res_dark.quality.quality_status == "rejected"
    assert "dark" in res_dark.quality.quality_message.lower()

    # Severely blurry image
    rows = [SheetRowSpec(i, f"Student {i}", f"4SO24CB{i:03d}", "P") for i in range(1, 11)]
    sheet = render_attendance_sheet(rows, seed=7)
    blurry = cv2.GaussianBlur(sheet, (31, 31), 12.0)
    res_blur = extract_sheet_cells(_encode_png(blurry))
    assert res_blur.quality.quality_status == "rejected"
    assert "blur" in res_blur.quality.quality_message.lower()


def test_extracts_30_rows_with_skew_and_shadow():
    rows = [
        SheetRowSpec(i, f"Student Name {i}", f"4SO24CB{i:03d}", "AB" if i % 5 == 0 else "P")
        for i in range(1, 31)
    ]
    sheet = render_attendance_sheet(rows, seed=11, skew_deg=4.5, add_shadow=True)
    result = extract_sheet_cells(_encode_png(sheet))
    assert result.quality.quality_status in ("ok", "warning")
    assert len(result.cells) == 30
    assert all(cell.mark_crop.size > 0 for cell in result.cells)


def test_extracts_60_students_under_latency_budget():
    # Two 30-row pages = 60 students, processed on CPU well under 10s
    pages = []
    for page_idx in range(2):
        start_no = page_idx * 30 + 1
        rows = [
            SheetRowSpec(i, f"Student {i}", f"4SO24CB{i:03d}", "P")
            for i in range(start_no, start_no + 30)
        ]
        pages.append(_encode_png(render_attendance_sheet(rows, seed=100 + page_idx)))

    t0 = time.perf_counter()
    total_cells = 0
    for p_bytes in pages:
        res = extract_sheet_cells(p_bytes)
        total_cells += len(res.cells)
    elapsed = time.perf_counter() - t0

    assert total_cells == 60
    assert elapsed < 10.0, f"CV pipeline took too long: {elapsed:.2f}s"


def test_multi_date_columns_extracts_rightmost_mark_column():
    rows = [SheetRowSpec(i, f"Student {i}", f"4SO24CB{i:03d}", "P") for i in range(1, 16)]
    sheet = render_attendance_sheet(rows, seed=22, multi_date_cols=3)
    res = extract_sheet_cells(_encode_png(sheet))
    assert len(res.cells) == 15
