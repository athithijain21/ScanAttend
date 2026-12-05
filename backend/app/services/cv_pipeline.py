"""Image preprocessing, quality scoring, table grid detection, and cell extraction."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import cv2
import numpy as np


@dataclass
class QualityReport:
    quality_score: float
    blur_score: float
    brightness_score: float
    skew_angle: float
    quality_status: str  # ok | warning | rejected
    quality_message: str


@dataclass
class ExtractedCell:
    row_index: int  # 1-based data row index within this page (excluding header)
    bbox: tuple[int, int, int, int]  # (x, y, w, h) in processed image coordinates
    mark_crop: np.ndarray  # grayscale 2D array of the attendance mark cell
    sl_no_crop: np.ndarray | None = None
    usn_crop: np.ndarray | None = None
    name_crop: np.ndarray | None = None


@dataclass
class PipelineResult:
    quality: QualityReport
    processed_image: np.ndarray  # BGR deskewed, shadow-corrected sheet image
    cells: list[ExtractedCell] = field(default_factory=list)
    table_bbox: tuple[int, int, int, int] | None = None
    col_boundaries: list[int] = field(default_factory=list)
    row_boundaries: list[int] = field(default_factory=list)


def _order_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]  # top-left
    rect[2] = pts[np.argmax(s)]  # bottom-right
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # top-right
    rect[3] = pts[np.argmax(diff)]  # bottom-left
    return rect


def _four_point_warp(image: np.ndarray, pts: np.ndarray) -> np.ndarray:
    rect = _order_points(pts)
    (tl, tr, br, bl) = rect

    width_a = float(np.linalg.norm(br - bl))
    width_b = float(np.linalg.norm(tr - tl))
    max_width = max(int(round(max(width_a, width_b))), 100)

    height_a = float(np.linalg.norm(tr - br))
    height_b = float(np.linalg.norm(tl - bl))
    max_height = max(int(round(max(height_a, height_b))), 100)

    dst = np.array(
        [
            [0, 0],
            [max_width - 1, 0],
            [max_width - 1, max_height - 1],
            [0, max_height - 1],
        ],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(rect, dst)
    return cv2.warpPerspective(
        image,
        matrix,
        (max_width, max_height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def detect_page_contour(gray: np.ndarray) -> np.ndarray | None:
    """Find a 4-corner page/sheet contour if the photo includes outer background margins."""
    h, w = gray.shape
    img_area = float(h * w)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 0.35 * img_area or area > 0.96 * img_area:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            return approx.reshape(4, 2).astype("float32")
    return None


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate dominant near-horizontal line skew angle in degrees."""
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    min_len = max(gray.shape[1] // 6, 40)
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180.0,
        threshold=80,
        minLineLength=min_len,
        maxLineGap=15,
    )
    if lines is None or len(lines) == 0:
        return 0.0

    angles: list[float] = []
    for line in lines[:, 0]:
        x1, y1, x2, y2 = line
        dx = x2 - x1
        dy = y2 - y1
        if abs(dx) < 20:
            continue
        angle = float(np.degrees(np.arctan2(dy, dx)))
        if -35.0 <= angle <= 35.0:
            angles.append(angle)
    if not angles:
        return 0.0
    return float(np.median(angles))


def rotate_image(image: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image by `-angle_deg` around its center to deskew."""
    if abs(angle_deg) < 0.25:
        return image
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    border_val = (255, 255, 255) if image.ndim == 3 else 255
    return cv2.warpAffine(
        image,
        mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )


def remove_shadows_and_enhance(gray: np.ndarray) -> np.ndarray:
    """Remove uneven lighting/shadows and boost contrast using CLAHE."""
    dilated = cv2.dilate(gray, np.ones((7, 7), np.uint8))
    ksize = max(31, (min(gray.shape[:2]) // 20) | 1)
    bg = cv2.medianBlur(dilated, ksize)
    bg = np.maximum(bg, 1)
    normalized = np.clip((gray.astype(np.float32) / bg.astype(np.float32)) * 255.0, 0, 255).astype(
        np.uint8
    )
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(normalized)


def assess_image_quality(
    image: np.ndarray,
    *,
    min_blur_reject: float = 30.0,
    min_blur_warn: float = 65.0,
    max_skew_reject: float = 22.0,
) -> QualityReport:
    """Compute blur, brightness, contrast, and skew metrics to warn or reject bad photos."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    skew = estimate_skew_angle(gray)

    issues: list[str] = []
    status = "ok"

    if blur_score < min_blur_reject:
        status = "rejected"
        issues.append("Image is too blurry — please hold steady and retake.")
    elif blur_score < min_blur_warn:
        status = "warning"
        issues.append("Image is slightly blurry; some marks may need manual review.")

    if brightness < 45.0:
        status = "rejected"
        issues.append("Image is too dark — please improve lighting and retake.")
    elif brightness < 75.0:
        if status != "rejected":
            status = "warning"
        issues.append("Image is dim; shadow removal applied.")
    elif brightness > 248.0 or contrast < 15.0:
        status = "rejected"
        issues.append("Image is washed out or blank — please retake with clear contrast.")

    if abs(skew) > max_skew_reject:
        status = "rejected"
        issues.append(f"Page is tilted by {skew:.1f}° — please align camera straight and retake.")
    elif abs(skew) > 8.0 and status == "ok":
        status = "warning"
        issues.append(f"Moderate tilt ({skew:.1f}°) corrected automatically.")

    # Composite normalized quality score in [0, 1]
    blur_norm = min(blur_score / 200.0, 1.0)
    bright_norm = max(0.0, 1.0 - abs(brightness - 165.0) / 140.0)
    skew_norm = max(0.0, 1.0 - abs(skew) / 25.0)
    score = round(0.45 * blur_norm + 0.30 * bright_norm + 0.25 * skew_norm, 3)

    message = " ".join(issues) if issues else "Image quality is good."
    return QualityReport(
        quality_score=score,
        blur_score=round(blur_score, 2),
        brightness_score=round(brightness, 2),
        skew_angle=round(skew, 2),
        quality_status=status,
        quality_message=message,
    )


def _cluster_line_positions(projection: np.ndarray, threshold_ratio: float, min_gap: int) -> list[int]:
    """Find line center indices from a 1D projection profile."""
    max_val = float(np.max(projection)) if projection.size else 0.0
    if max_val <= 0:
        return []
    indices = np.where(projection >= max_val * threshold_ratio)[0]
    if indices.size == 0:
        return []

    clusters: list[list[int]] = [[int(indices[0])]]
    for idx in indices[1:]:
        idx_int = int(idx)
        if idx_int - clusters[-1][-1] <= min_gap:
            clusters[-1].append(idx_int)
        else:
            clusters.append([idx_int])

    return [int(round(sum(c) / len(c))) for c in clusters]


def detect_table_grid(
    enhanced_gray: np.ndarray,
    *,
    mark_col_index: int = -1,
) -> tuple[tuple[int, int, int, int] | None, list[int], list[int]]:
    """
    Detect horizontal and vertical table grid lines via adaptive thresholding + morphology.
    Returns `(table_bbox, x_lines, y_lines)`.
    """
    h, w = enhanced_gray.shape
    binary = cv2.adaptiveThreshold(
        enhanced_gray,
        255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY_INV,
        15,
        8,
    )

    horiz_kernel_len = max(25, w // 18)
    vert_kernel_len = max(25, h // 18)
    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (horiz_kernel_len, 1))
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, vert_kernel_len))

    horiz_lines = cv2.erode(binary, horiz_kernel, iterations=1)
    horiz_lines = cv2.dilate(horiz_lines, horiz_kernel, iterations=1)

    vert_lines = cv2.erode(binary, vert_kernel, iterations=1)
    vert_lines = cv2.dilate(vert_lines, vert_kernel, iterations=1)

    grid_mask = cv2.bitwise_or(horiz_lines, vert_lines)
    contours, _ = cv2.findContours(grid_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, [], []

    largest = max(contours, key=cv2.contourArea)
    tx, ty, tw, th = cv2.boundingRect(largest)
    if tw < w * 0.25 or th < h * 0.15:
        return None, [], []

    # Restrict line projection to the detected table region
    h_roi = horiz_lines[ty : ty + th, tx : tx + tw]
    v_roi = vert_lines[ty : ty + th, tx : tx + tw]

    y_proj = h_roi.sum(axis=1) / 255.0
    x_proj = v_roi.sum(axis=0) / 255.0

    # Lines should span a substantial fraction of table width/height
    y_rel = _cluster_line_positions(
        np.where(y_proj >= tw * 0.45, y_proj, 0.0), threshold_ratio=0.35, min_gap=max(6, th // 120)
    )
    x_rel = _cluster_line_positions(
        np.where(x_proj >= th * 0.45, x_proj, 0.0), threshold_ratio=0.35, min_gap=max(8, tw // 80)
    )

    y_lines = [ty + y for y in y_rel]
    x_lines = [tx + x for x in x_rel]

    # Ensure outer table boundaries are included if edge lines were slightly clipped
    if not y_lines or y_lines[0] - ty > 12:
        y_lines.insert(0, ty)
    if (ty + th) - y_lines[-1] > 12:
        y_lines.append(ty + th)

    if not x_lines or x_lines[0] - tx > 12:
        x_lines.insert(0, tx)
    if (tx + tw) - x_lines[-1] > 12:
        x_lines.append(tx + tw)

    _ = mark_col_index
    return (tx, ty, tw, th), x_lines, y_lines


def _trim_cell_borders(crop: np.ndarray, pad_ratio: float = 0.08) -> np.ndarray:
    """Trim inner border pixels so grid lines don't pollute mark classification."""
    ch, cw = crop.shape[:2]
    px = max(2, int(round(cw * pad_ratio)))
    py = max(2, int(round(ch * pad_ratio)))
    if ch - 2 * py < 8 or cw - 2 * px < 8:
        return crop
    return crop[py : ch - py, px : cw - px]


def extract_sheet_cells(
    image_bytes: bytes,
    *,
    mark_col_index: int = -1,
    skip_header: bool = True,
) -> PipelineResult:
    """
    Run the full CV preprocessing & grid extraction pipeline on a raw uploaded image.
    """
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError("Unable to decode image bytes")

    # Downscale huge phone camera photos (>2200px) for <1s CPU latency while keeping crisp text
    h, w = bgr.shape[:2]
    max_dim = max(h, w)
    if max_dim > 2200:
        scale = 2200.0 / max_dim
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    quality = assess_image_quality(bgr)
    if quality.quality_status == "rejected":
        return PipelineResult(quality=quality, processed_image=bgr, cells=[])

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    page_quad = detect_page_contour(gray)
    if page_quad is not None:
        bgr = _four_point_warp(bgr, page_quad)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    residual_skew = estimate_skew_angle(gray)
    if abs(residual_skew) >= 0.3 and abs(residual_skew) <= 22.0:
        bgr = rotate_image(bgr, residual_skew)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    enhanced_gray = remove_shadows_and_enhance(gray)
    processed_bgr = cv2.cvtColor(enhanced_gray, cv2.COLOR_GRAY2BGR)

    table_bbox, x_lines, y_lines = detect_table_grid(enhanced_gray, mark_col_index=mark_col_index)
    if table_bbox is None or len(x_lines) < 3 or len(y_lines) < 3:
        # Warn if grid couldn't be extracted
        quality = QualityReport(
            quality_score=min(quality.quality_score, 0.35),
            blur_score=quality.blur_score,
            brightness_score=quality.brightness_score,
            skew_angle=quality.skew_angle,
            quality_status="rejected",
            quality_message="Could not detect attendance table grid. Please ensure the full printed table is visible.",
        )
        return PipelineResult(quality=quality, processed_image=processed_bgr, cells=[])

    num_cols = len(x_lines) - 1
    target_col = mark_col_index if mark_col_index >= 0 else (num_cols + mark_col_index)
    target_col = max(0, min(target_col, num_cols - 1))

    start_row = 1 if (skip_header and len(y_lines) - 1 >= 2) else 0
    cells: list[ExtractedCell] = []

    for r_idx in range(start_row, len(y_lines) - 1):
        y1, y2 = y_lines[r_idx], y_lines[r_idx + 1]
        if y2 - y1 < 10:
            continue

        mx1, mx2 = x_lines[target_col], x_lines[target_col + 1]
        raw_mark = enhanced_gray[y1:y2, mx1:mx2]
        mark_crop = _trim_cell_borders(raw_mark)

        sl_crop = _trim_cell_borders(enhanced_gray[y1:y2, x_lines[0] : x_lines[1]]) if num_cols >= 2 else None
        name_crop = (
            _trim_cell_borders(enhanced_gray[y1:y2, x_lines[1] : x_lines[2]]) if num_cols >= 3 else None
        )
        usn_crop = (
            _trim_cell_borders(enhanced_gray[y1:y2, x_lines[2] : x_lines[3]]) if num_cols >= 4 else None
        )

        cells.append(
            ExtractedCell(
                row_index=len(cells) + 1,
                bbox=(int(mx1), int(y1), int(mx2 - mx1), int(y2 - y1)),
                mark_crop=mark_crop,
                sl_no_crop=sl_crop,
                usn_crop=usn_crop,
                name_crop=name_crop,
            )
        )

    return PipelineResult(
        quality=quality,
        processed_image=processed_bgr,
        cells=cells,
        table_bbox=table_bbox,
        col_boundaries=x_lines,
        row_boundaries=y_lines,
    )
