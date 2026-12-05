"""Admin endpoints for retention cleanup and ML feedback crop collection."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User
from app.security import require_admin
from app.services.storage import export_verified_crops_for_training, purge_expired_images


router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/retention-cleanup")
def run_retention_cleanup(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    """Purge raw and processed uploaded images past IMAGE_RETENTION_DAYS."""
    deleted = purge_expired_images(db, actor_user_id=admin.id)
    return {"deleted_images": deleted}


@router.post("/export-feedback-crops")
def export_feedback_crops(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> dict:
    """Export faculty-verified/corrected cell crops for CNN fine-tuning."""
    out_dir = get_settings().STORAGE_DIR / "ml_feedback_crops"
    counts = export_verified_crops_for_training(db, out_dir)
    return {"output_dir": str(out_dir), "exported_counts": counts}
