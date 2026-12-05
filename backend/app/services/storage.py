"""Secure image storage, retention cleanup, and ML feedback export."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AttendanceRecord, UploadedImage
from app.services.audit import log_audit


def session_storage_dir(session_id: int) -> Path:
    settings = get_settings()
    path = settings.STORAGE_DIR / "sessions" / str(session_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_raw_upload(session_id: int, page_number: int, original_filename: str, content: bytes) -> Path:
    suffix = Path(original_filename).suffix.lower() or ".png"
    if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
        suffix = ".png"
    dest = session_storage_dir(session_id) / f"page_{page_number}_{uuid.uuid4().hex[:8]}{suffix}"
    dest.write_bytes(content)
    return dest


def save_processed_sheet(session_id: int, page_number: int, bgr_image: np.ndarray) -> Path:
    dest = session_storage_dir(session_id) / f"processed_{page_number}_{uuid.uuid4().hex[:8]}.png"
    cv2.imwrite(str(dest), bgr_image)
    return dest


def save_cell_crop(session_id: int, page_number: int, row_idx: int, crop: np.ndarray) -> Path:
    crops_dir = session_storage_dir(session_id) / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    dest = crops_dir / f"p{page_number}_r{row_idx:03d}_{uuid.uuid4().hex[:6]}.png"
    cv2.imwrite(str(dest), crop)
    return dest


def compute_expiry() -> datetime:
    days = get_settings().IMAGE_RETENTION_DAYS
    return datetime.now(timezone.utc) + timedelta(days=days)


def purge_expired_images(db: Session, *, actor_user_id: int | None = None) -> int:
    """Delete raw and processed sheet files past their retention expiration."""
    now = datetime.now(timezone.utc)
    expired = db.scalars(
        select(UploadedImage).where(
            UploadedImage.deleted_at.is_(None),
            UploadedImage.expires_at <= now,
        )
    ).all()

    deleted_count = 0
    for img in expired:
        for p_str in (img.stored_path, img.processed_path):
            if p_str:
                p = Path(p_str)
                if p.exists():
                    p.unlink(missing_ok=True)
        img.deleted_at = now
        deleted_count += 1

    if deleted_count > 0:
        log_audit(
            db,
            "RETENTION_CLEANUP",
            user_id=actor_user_id,
            details={"deleted_images": deleted_count},
        )
        db.commit()
    return deleted_count


def export_verified_crops_for_training(db: Session, output_dir: Path) -> dict[str, int]:
    """Copy faculty-verified cell crops into `<output_dir>/<P|AB>/` for CNN fine-tuning."""
    counts = {"P": 0, "AB": 0}
    for label in ("P", "AB"):
        (output_dir / label).mkdir(parents=True, exist_ok=True)

    records = db.scalars(
        select(AttendanceRecord).where(
            AttendanceRecord.source.in_(("verified", "manual")),
            AttendanceRecord.status.in_(("P", "AB")),
            AttendanceRecord.cell_image_path.is_not(None),
        )
    ).all()

    for rec in records:
        src = Path(rec.cell_image_path)
        if not src.exists():
            continue
        dst = output_dir / rec.status / f"rec_{rec.id}_{src.name}"
        if not dst.exists():
            dst.write_bytes(src.read_bytes())
        counts[rec.status] += 1

    return counts
