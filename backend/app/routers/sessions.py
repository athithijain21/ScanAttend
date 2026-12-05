"""Attendance session lifecycle, image upload/scanning, verification, and overrides."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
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
    UploadedImage,
    User,
)
from app.schemas import (
    AttendanceRecordOut,
    BulkVerifyRequest,
    SessionCreateRequest,
    SessionDetailOut,
    SessionSummaryOut,
    UploadedImageOut,
    VerifyRecordRequest,
)
from app.security import get_current_user
from app.services.audit import log_audit
from app.services.cv_pipeline import extract_sheet_cells
from app.services.matching import RosterEntry, match_row_to_roster
from app.services.recognizer import evaluate_flagging, get_recognizer
from app.services.storage import (
    compute_expiry,
    save_cell_crop,
    save_processed_sheet,
    save_raw_upload,
)


router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _ensure_session_access(db: Session, session_id: int, user: User) -> AttendanceSession:
    session = db.get(AttendanceSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Attendance session not found")
    if user.role != "admin" and session.faculty_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized for this attendance session")
    return session


def _resolve_user_from_header_or_query(
    db: Session,
    request: Request,
    token: str | None,
) -> User:
    raw_token = token
    if not raw_token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_token = auth_header[7:].strip()
    if not raw_token:
        raise HTTPException(status_code=401, detail="Authentication required")
    settings = get_settings()
    try:
        payload = jwt.decode(raw_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid user")
    return user


def recompute_session_counts(db: Session, session: AttendanceSession) -> None:
    records = db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.session_id == session.id)
    ).all()
    session.total_students = len(records)
    session.present_count = sum(1 for r in records if r.status == "P")
    session.absent_count = sum(1 for r in records if r.status == "AB")
    session.flagged_count = sum(1 for r in records if r.status == "FLAGGED")
    session.auto_read_count = sum(1 for r in records if r.source == "auto" and r.status in ("P", "AB"))
    session.verified_count = sum(1 for r in records if r.source in ("verified", "manual"))
    if session.status not in ("submitted", "superseded"):
        session.status = "needs_verification" if session.flagged_count > 0 else (
            "ready" if session.total_students > 0 else "draft"
        )


def serialize_session_summary(db: Session, s: AttendanceSession) -> SessionSummaryOut:
    cls = db.get(ClassSection, s.class_id)
    subj = db.get(Subject, s.subject_id)
    return SessionSummaryOut(
        id=s.id,
        class_id=s.class_id,
        class_name=cls.name if cls else None,
        subject_id=s.subject_id,
        subject_code=subj.code if subj else None,
        subject_name=subj.name if subj else None,
        faculty_id=s.faculty_id,
        session_date=s.session_date,
        status=s.status,
        confidence_threshold=s.confidence_threshold,
        total_students=s.total_students,
        present_count=s.present_count,
        absent_count=s.absent_count,
        auto_read_count=s.auto_read_count,
        verified_count=s.verified_count,
        flagged_count=s.flagged_count,
        continuo_mode=s.continuo_mode,
        export_file_path=s.export_file_path,
        export_message=s.export_message,
        submitted_at=s.submitted_at,
        created_at=s.created_at,
    )


def serialize_session_detail(db: Session, s: AttendanceSession) -> SessionDetailOut:
    summary = serialize_session_summary(db, s)
    enrollments = dict(
        db.execute(
            select(Enrollment.student_id, Enrollment.roll_no).where(Enrollment.class_id == s.class_id)
        ).all()
    )
    students = {
        st.id: st
        for st in db.scalars(
            select(Student)
            .join(Enrollment, Enrollment.student_id == Student.id)
            .where(Enrollment.class_id == s.class_id)
        ).all()
    }

    images = db.scalars(
        select(UploadedImage)
        .where(UploadedImage.session_id == s.id)
        .order_by(UploadedImage.page_number, UploadedImage.id)
    ).all()
    img_outs = [
        UploadedImageOut(
            id=img.id,
            page_number=img.page_number,
            original_filename=img.original_filename,
            image_url=f"/api/sessions/{s.id}/images/{img.id}?kind=processed"
            if img.deleted_at is None
            else None,
            processed_url=f"/api/sessions/{s.id}/images/{img.id}?kind=processed"
            if img.deleted_at is None
            else None,
            quality_score=img.quality_score,
            blur_score=img.blur_score,
            brightness_score=img.brightness_score,
            skew_angle=img.skew_angle,
            quality_status=img.quality_status,
            quality_message=img.quality_message,
            rows_detected=img.rows_detected,
            created_at=img.created_at,
        )
        for img in images
    ]

    records = db.scalars(
        select(AttendanceRecord)
        .where(AttendanceRecord.session_id == s.id)
        .order_by(AttendanceRecord.id)
    ).all()
    rec_outs: list[AttendanceRecordOut] = []
    for rec in records:
        st = students.get(rec.student_id) if rec.student_id else None
        bbox = json.loads(rec.bbox_json) if rec.bbox_json else None
        rec_outs.append(
            AttendanceRecordOut(
                id=rec.id,
                session_id=rec.session_id,
                student_id=rec.student_id,
                roll_no=enrollments.get(rec.student_id) if rec.student_id else rec.sl_no_detected,
                student_usn=st.usn if st else rec.usn_detected,
                student_name=st.name if st else rec.name_detected,
                sl_no_detected=rec.sl_no_detected,
                usn_detected=rec.usn_detected,
                name_detected=rec.name_detected,
                match_score=rec.match_score,
                match_method=rec.match_method,
                match_mismatch=rec.match_mismatch,
                raw_prediction=rec.raw_prediction,
                status=rec.status,
                source=rec.source,
                confidence=rec.confidence,
                flagged_reason=rec.flagged_reason,
                cell_image_url=f"/api/sessions/{s.id}/records/{rec.id}/crop"
                if rec.cell_image_path
                else None,
                bbox=bbox,
                verified_at=rec.verified_at,
            )
        )

    return SessionDetailOut(
        **summary.model_dump(),
        uploaded_images=img_outs,
        records=rec_outs,
    )


@router.post("", response_model=SessionSummaryOut, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SessionSummaryOut:
    cls = db.get(ClassSection, payload.class_id)
    subj = db.get(Subject, payload.subject_id)
    if cls is None or subj is None or subj.class_id != cls.id:
        raise HTTPException(status_code=404, detail="Invalid class or subject")

    if current_user.role != "admin" and subj.faculty_id != current_user.id and cls.faculty_id != current_user.id:
        raise HTTPException(status_code=403, detail="You are not assigned to this class/subject")

    existing = db.scalar(
        select(AttendanceSession).where(
            AttendanceSession.class_id == payload.class_id,
            AttendanceSession.subject_id == payload.subject_id,
            AttendanceSession.session_date == payload.session_date,
            AttendanceSession.status == "submitted",
        )
    )
    if existing is not None and not payload.allow_overwrite:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Attendance already submitted for {subj.code} on {payload.session_date} "
                f"(session #{existing.id}). Enable overwrite to re-scan."
            ),
        )

    session = AttendanceSession(
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        faculty_id=current_user.id,
        session_date=payload.session_date,
        confidence_threshold=payload.confidence_threshold,
        status="draft",
    )
    db.add(session)
    db.flush()

    if existing is not None and payload.allow_overwrite:
        log_audit(
            db,
            "DUPLICATE_SESSION_OVERWRITE_STARTED",
            user_id=current_user.id,
            session_id=session.id,
            details={"previous_session_id": existing.id, "session_date": str(payload.session_date)},
        )
    else:
        log_audit(
            db,
            "SESSION_CREATED",
            user_id=current_user.id,
            session_id=session.id,
            details={"class_id": cls.id, "subject_id": subj.id, "session_date": str(payload.session_date)},
        )

    db.commit()
    db.refresh(session)
    return serialize_session_summary(db, session)


@router.get("", response_model=list[SessionSummaryOut])
def list_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SessionSummaryOut]:
    stmt = select(AttendanceSession).order_by(AttendanceSession.created_at.desc(), AttendanceSession.id.desc())
    if current_user.role != "admin":
        stmt = stmt.where(AttendanceSession.faculty_id == current_user.id)
    sessions = db.scalars(stmt).all()
    return [serialize_session_summary(db, s) for s in sessions]


@router.get("/{session_id}", response_model=SessionDetailOut)
def get_session_detail(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SessionDetailOut:
    session = _ensure_session_access(db, session_id, current_user)
    return serialize_session_detail(db, session)


@router.post("/{session_id}/scan", response_model=SessionDetailOut)
async def scan_session_sheets(
    session_id: int,
    files: list[UploadFile] = File(...),
    mark_col_index: int = Form(-1),
    replace_existing: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SessionDetailOut:
    """
    Upload one or more attendance sheet page images, run CV preprocessing & grid detection,
    classify marks with the CNN recognizer, match to the class roster, and flag uncertain rows.
    """
    session = _ensure_session_access(db, session_id, current_user)
    if not files:
        raise HTTPException(status_code=400, detail="At least one sheet image is required")

    settings = get_settings()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024

    # Load class roster ordered by roll_no
    roster_rows = db.execute(
        select(Student, Enrollment.roll_no)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .where(Enrollment.class_id == session.class_id, Enrollment.is_active.is_(True))
        .order_by(Enrollment.roll_no)
    ).all()
    roster = [
        RosterEntry(student_id=st.id, roll_no=roll_no, usn=st.usn, name=st.name)
        for st, roll_no in roster_rows
    ]

    page_results = []
    raw_uploads: list[tuple[int, str, bytes]] = []

    for idx, upload in enumerate(files, start=1):
        content = await upload.read()
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File '{upload.filename}' exceeds {settings.MAX_UPLOAD_MB} MB limit",
            )
        try:
            pipeline_res = extract_sheet_cells(content, mark_col_index=mark_col_index)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid image '{upload.filename}': {exc}") from exc

        if pipeline_res.quality.quality_status == "rejected":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "message": f"Page {idx} ({upload.filename}) rejected: {pipeline_res.quality.quality_message}",
                    "page_number": idx,
                    "quality_status": pipeline_res.quality.quality_status,
                    "quality_score": pipeline_res.quality.quality_score,
                    "blur_score": pipeline_res.quality.blur_score,
                    "brightness_score": pipeline_res.quality.brightness_score,
                    "skew_angle": pipeline_res.quality.skew_angle,
                },
            )
        page_results.append(pipeline_res)
        raw_uploads.append((idx, upload.filename or f"page_{idx}.png", content))

    if replace_existing:
        db.query(AttendanceRecord).filter(AttendanceRecord.session_id == session.id).delete()
        db.query(UploadedImage).filter(UploadedImage.session_id == session.id).delete()
        db.flush()

    # Run batch CNN classification across all extracted cells from all pages
    all_cells = []
    for page_num, p_res in enumerate(page_results, start=1):
        for cell in p_res.cells:
            all_cells.append((page_num, cell))

    recognizer = get_recognizer(settings.RECOGNIZER_BACKEND, settings.MODEL_WEIGHTS_PATH)
    predictions = recognizer.predict_batch([cell.mark_crop for _, cell in all_cells])

    # Save uploaded & processed page images
    expires_at = compute_expiry()
    page_image_ids: dict[int, int] = {}
    for (page_num, orig_name, content), p_res in zip(raw_uploads, page_results):
        raw_path = save_raw_upload(session.id, page_num, orig_name, content)
        proc_path = save_processed_sheet(session.id, page_num, p_res.processed_image)
        img_row = UploadedImage(
            session_id=session.id,
            page_number=page_num,
            original_filename=orig_name,
            stored_path=str(raw_path),
            processed_path=str(proc_path),
            quality_score=p_res.quality.quality_score,
            blur_score=p_res.quality.blur_score,
            brightness_score=p_res.quality.brightness_score,
            skew_angle=p_res.quality.skew_angle,
            quality_status=p_res.quality.quality_status,
            quality_message=p_res.quality.quality_message,
            rows_detected=len(p_res.cells),
            expires_at=expires_at,
        )
        db.add(img_row)
        db.flush()
        page_image_ids[page_num] = img_row.id

    # Create AttendanceRecord entries
    for global_row_idx, ((page_num, cell), pred) in enumerate(zip(all_cells, predictions), start=1):
        match = match_row_to_roster(
            roster,
            sl_no_detected=global_row_idx if roster else None,
            row_index_fallback=global_row_idx,
        )
        decision = evaluate_flagging(
            pred,
            confidence_threshold=session.confidence_threshold,
            match_mismatch=match.match_mismatch,
            student_found=match.student_id is not None,
        )
        crop_path = save_cell_crop(session.id, page_num, global_row_idx, cell.mark_crop)
        bx, by, bw, bh = cell.bbox
        bbox_payload = {
            "page": page_num,
            "image_id": page_image_ids[page_num],
            "x": bx,
            "y": by,
            "w": bw,
            "h": bh,
            "img_w": int(page_results[page_num - 1].processed_image.shape[1]),
            "img_h": int(page_results[page_num - 1].processed_image.shape[0]),
        }

        db.add(
            AttendanceRecord(
                session_id=session.id,
                student_id=match.student_id,
                sl_no_detected=global_row_idx,
                usn_detected=match.usn,
                name_detected=match.name,
                match_score=match.match_score,
                match_method=match.match_method,
                match_mismatch=match.match_mismatch,
                raw_prediction=pred.label,
                status=decision.status,
                source=decision.source,
                confidence=pred.confidence,
                flagged_reason=decision.flagged_reason,
                cell_image_path=str(crop_path),
                bbox_json=json.dumps(bbox_payload),
            )
        )

    db.flush()
    recompute_session_counts(db, session)
    log_audit(
        db,
        "SHEET_SCANNED",
        user_id=current_user.id,
        session_id=session.id,
        details={
            "pages": len(page_results),
            "cells_extracted": len(all_cells),
            "flagged": session.flagged_count,
            "auto_read": session.auto_read_count,
        },
    )
    db.commit()
    db.refresh(session)
    return serialize_session_detail(db, session)


@router.patch("/{session_id}/records/{record_id}", response_model=AttendanceRecordOut)
def verify_or_override_record(
    session_id: int,
    record_id: int,
    payload: VerifyRecordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AttendanceRecordOut:
    """Verify a flagged record or override any auto-read mark."""
    session = _ensure_session_access(db, session_id, current_user)
    record = db.get(AttendanceRecord, record_id)
    if record is None or record.session_id != session.id:
        raise HTTPException(status_code=404, detail="Attendance record not found")

    prev_status = record.status
    was_flagged = prev_status == "FLAGGED" or record.flagged_reason is not None

    record.status = payload.status
    record.source = "verified" if was_flagged else "manual"
    record.verified_by = current_user.id
    record.verified_at = datetime.now(timezone.utc)

    recompute_session_counts(db, session)
    log_audit(
        db,
        "MARK_VERIFIED" if was_flagged else "MARK_OVERRIDDEN",
        user_id=current_user.id,
        session_id=session.id,
        details={
            "record_id": record.id,
            "previous_status": prev_status,
            "new_status": payload.status,
            "raw_prediction": record.raw_prediction,
        },
    )
    db.commit()
    db.refresh(record)

    st = db.get(Student, record.student_id) if record.student_id else None
    roll_no = None
    if record.student_id:
        roll_no = db.scalar(
            select(Enrollment.roll_no).where(
                Enrollment.class_id == session.class_id,
                Enrollment.student_id == record.student_id,
            )
        )

    return AttendanceRecordOut(
        id=record.id,
        session_id=record.session_id,
        student_id=record.student_id,
        roll_no=roll_no or record.sl_no_detected,
        student_usn=st.usn if st else record.usn_detected,
        student_name=st.name if st else record.name_detected,
        sl_no_detected=record.sl_no_detected,
        usn_detected=record.usn_detected,
        name_detected=record.name_detected,
        match_score=record.match_score,
        match_method=record.match_method,
        match_mismatch=record.match_mismatch,
        raw_prediction=record.raw_prediction,
        status=record.status,
        source=record.source,
        confidence=record.confidence,
        flagged_reason=record.flagged_reason,
        cell_image_url=f"/api/sessions/{session.id}/records/{record.id}/crop"
        if record.cell_image_path
        else None,
        bbox=json.loads(record.bbox_json) if record.bbox_json else None,
        verified_at=record.verified_at,
    )


@router.post("/{session_id}/records/bulk-verify", response_model=SessionDetailOut)
def bulk_verify_records(
    session_id: int,
    payload: BulkVerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SessionDetailOut:
    """Apply multiple verification/override updates in one request."""
    session = _ensure_session_access(db, session_id, current_user)
    now = datetime.now(timezone.utc)

    for item in payload.updates:
        rec_id = item.get("record_id")
        new_status = item.get("status")
        if new_status not in ("P", "AB"):
            raise HTTPException(status_code=400, detail="Status must be 'P' or 'AB'")
        rec = db.get(AttendanceRecord, rec_id)
        if rec is None or rec.session_id != session.id:
            raise HTTPException(status_code=404, detail=f"Record {rec_id} not found")
        was_flagged = rec.status == "FLAGGED" or rec.flagged_reason is not None
        rec.status = new_status
        rec.source = "verified" if was_flagged else "manual"
        rec.verified_by = current_user.id
        rec.verified_at = now

    recompute_session_counts(db, session)
    log_audit(
        db,
        "BULK_VERIFY",
        user_id=current_user.id,
        session_id=session.id,
        details={"count": len(payload.updates)},
    )
    db.commit()
    db.refresh(session)
    return serialize_session_detail(db, session)


@router.get("/{session_id}/images/{image_id}")
def get_session_image(
    session_id: int,
    image_id: int,
    request: Request,
    kind: str = Query("processed"),
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Serve processed or raw sheet image for the full-sheet overlay."""
    user = _resolve_user_from_header_or_query(db, request, token)
    _ensure_session_access(db, session_id, user)
    img = db.get(UploadedImage, image_id)
    if img is None or img.session_id != session_id or img.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Image not found or expired")
    path_str = img.processed_path if kind == "processed" and img.processed_path else img.stored_path
    path = Path(path_str)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Image file no longer available")
    return FileResponse(path)


@router.get("/{session_id}/records/{record_id}/crop")
def get_record_crop(
    session_id: int,
    record_id: int,
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Serve the cropped attendance mark cell PNG."""
    user = _resolve_user_from_header_or_query(db, request, token)
    _ensure_session_access(db, session_id, user)
    rec = db.get(AttendanceRecord, record_id)
    if rec is None or rec.session_id != session.id or not rec.cell_image_path:
        raise HTTPException(status_code=404, detail="Crop image not found")
    path = Path(rec.cell_image_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Crop file missing")
    return FileResponse(path)
