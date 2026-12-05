"""Continuo upload, Excel/CSV export, re-export, and duplicate submission control."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import (
    AttendanceRecord,
    AttendanceSession,
    ClassSection,
    Enrollment,
    Student,
    Subject,
    User,
)
from app.routers.sessions import _ensure_session_access, recompute_session_counts
from app.schemas import ExportResponse, SubmitSessionRequest
from app.security import get_current_user
from app.services.audit import log_audit
from app.services.continuo import ContinuoExportRow, get_uploader


router = APIRouter(prefix="/api/export", tags=["export"])


def _build_export_rows(db: Session, session: AttendanceSession, subject: Subject) -> list[ContinuoExportRow]:
    enrollments = dict(
        db.execute(
            select(Enrollment.student_id, Enrollment.roll_no).where(Enrollment.class_id == session.class_id)
        ).all()
    )
    students = {
        st.id: st
        for st in db.scalars(
            select(Student)
            .join(Enrollment, Enrollment.student_id == Student.id)
            .where(Enrollment.class_id == session.class_id)
        ).all()
    }
    records = db.scalars(
        select(AttendanceRecord)
        .where(AttendanceRecord.session_id == session.id)
        .order_by(AttendanceRecord.id)
    ).all()

    export_rows: list[ContinuoExportRow] = []
    for idx, rec in enumerate(records, start=1):
        st = students.get(rec.student_id) if rec.student_id else None
        sl_no = enrollments.get(rec.student_id) if rec.student_id else (rec.sl_no_detected or idx)
        export_rows.append(
            ContinuoExportRow(
                sl_no=sl_no or idx,
                usn=st.usn if st else (rec.usn_detected or "UNKNOWN"),
                student_name=st.name if st else (rec.name_detected or "Unmatched Student"),
                subject_code=subject.code,
                session_date=session.session_date.isoformat(),
                status=rec.status,
                source=rec.source,
                confidence=rec.confidence,
            )
        )
    export_rows.sort(key=lambda r: r.sl_no)
    return export_rows


@router.post("/sessions/{session_id}/submit", response_model=ExportResponse)
def submit_and_export_session(
    session_id: int,
    payload: SubmitSessionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ExportResponse:
    """
    Finalize and submit a verified session to Continuo (or export Excel/CSV).
    Blocks submission if any flagged entries remain unresolved, and prevents
    duplicate submissions for (class_id, subject_id, session_date) unless allow_overwrite=True.
    """
    session = _ensure_session_access(db, session_id, current_user)
    recompute_session_counts(db, session)

    if session.total_students == 0:
        raise HTTPException(status_code=400, detail="No attendance records scanned in this session")

    if session.flagged_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{session.flagged_count} flagged mark(s) still need faculty verification before submit.",
        )

    existing_submitted = db.scalar(
        select(AttendanceSession).where(
            AttendanceSession.id != session.id,
            AttendanceSession.class_id == session.class_id,
            AttendanceSession.subject_id == session.subject_id,
            AttendanceSession.session_date == session.session_date,
            AttendanceSession.status == "submitted",
        )
    )
    if existing_submitted is not None and not payload.allow_overwrite:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Duplicate upload blocked: session #{existing_submitted.id} was already submitted "
                f"for this class, subject, and date ({session.session_date}). Pass allow_overwrite=true to supersede."
            ),
        )

    cls = db.get(ClassSection, session.class_id)
    subj = db.get(Subject, session.subject_id)
    rows = _build_export_rows(db, session, subj)

    uploader = get_uploader(payload.uploader_mode)
    result = uploader.upload(
        session_id=session.id,
        class_name=cls.name if cls else "",
        subject_code=subj.code if subj else "",
        session_date=session.session_date.isoformat(),
        rows=rows,
        export_format=payload.export_format,
    )

    session.continuo_mode = payload.uploader_mode
    session.export_message = result.message

    if result.success:
        if existing_submitted is not None and payload.allow_overwrite:
            existing_submitted.status = "superseded"
            log_audit(
                db,
                "DUPLICATE_OVERWRITE_SUBMITTED",
                user_id=current_user.id,
                session_id=session.id,
                details={
                    "superseded_session_id": existing_submitted.id,
                    "session_date": str(session.session_date),
                },
            )
        session.status = "submitted"
        session.submitted_at = datetime.now(timezone.utc)
        if result.file_path is not None:
            session.export_file_path = str(result.file_path)
        log_audit(
            db,
            "SESSION_SUBMITTED",
            user_id=current_user.id,
            session_id=session.id,
            details={
                "mode": payload.uploader_mode,
                "format": payload.export_format,
                "present": session.present_count,
                "absent": session.absent_count,
                "filename": result.filename,
            },
        )
    else:
        session.status = "export_failed"
        log_audit(
            db,
            "EXPORT_FAILED",
            user_id=current_user.id,
            session_id=session.id,
            details={"mode": payload.uploader_mode, "message": result.message},
        )

    db.commit()
    return ExportResponse(
        session_id=session.id,
        success=result.success,
        mode=result.mode,
        message=result.message,
        download_url=f"/api/export/sessions/{session.id}/download" if result.file_path else None,
        filename=result.filename,
    )


@router.post("/sessions/{session_id}/re-export", response_model=ExportResponse)
def reexport_session(
    session_id: int,
    export_format: str = Query("xlsx", pattern="^(xlsx|csv)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ExportResponse:
    """Re-generate an Excel/CSV export for any verified/submitted session."""
    session = _ensure_session_access(db, session_id, current_user)
    if session.flagged_count > 0:
        raise HTTPException(status_code=409, detail="Resolve flagged marks before exporting")

    cls = db.get(ClassSection, session.class_id)
    subj = db.get(Subject, session.subject_id)
    rows = _build_export_rows(db, session, subj)
    uploader = get_uploader("file_export")
    result = uploader.upload(
        session_id=session.id,
        class_name=cls.name if cls else "",
        subject_code=subj.code if subj else "",
        session_date=session.session_date.isoformat(),
        rows=rows,
        export_format=export_format,
    )
    session.export_file_path = str(result.file_path) if result.file_path else session.export_file_path
    session.export_message = result.message
    log_audit(
        db,
        "EXPORT_REGENERATED",
        user_id=current_user.id,
        session_id=session.id,
        details={"format": export_format, "filename": result.filename},
    )
    db.commit()
    return ExportResponse(
        session_id=session.id,
        success=result.success,
        mode=result.mode,
        message=result.message,
        download_url=f"/api/export/sessions/{session.id}/download",
        filename=result.filename,
    )


@router.get("/sessions/{session_id}/download")
def download_export_file(
    session_id: int,
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Download the generated Excel or CSV file (supports Bearer header or ?token=)."""
    raw_token = token
    if not raw_token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_token = auth_header[7:].strip()
    if not raw_token:
        raise HTTPException(status_code=401, detail="Download token required")
    settings = get_settings()
    try:
        payload = jwt.decode(raw_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid user")

    session = _ensure_session_access(db, session_id, user)
    if not session.export_file_path:
        raise HTTPException(status_code=404, detail="No export file generated for this session yet")
    path = Path(session.export_file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Export file not found on disk")

    media_type = (
        "text/csv"
        if path.suffix.lower() == ".csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return FileResponse(path, filename=path.name, media_type=media_type)
