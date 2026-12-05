"""Student roster management and CSV import endpoints."""

from __future__ import annotations

import csv
import io
import re

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ClassSection, Enrollment, Student, Subject, User
from app.schemas import RosterImportResult, StudentOut
from app.security import get_current_user, require_admin
from app.services.audit import log_audit


router = APIRouter(prefix="/api/roster", tags=["roster"])

USN_PATTERN = re.compile(r"^[0-9A-Z]{6,20}$")


def _ensure_class_access(db: Session, class_id: int, user: User) -> ClassSection:
    cls = db.get(ClassSection, class_id)
    if cls is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class section not found")
    if user.role == "admin":
        return cls
    teaches = db.scalar(
        select(Subject.id).where(Subject.class_id == class_id, Subject.faculty_id == user.id)
    )
    if cls.faculty_id != user.id and teaches is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not assigned to this class")
    return cls


def _pick_col(row: dict[str, str], candidates: tuple[str, ...]) -> str:
    lowered = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for candidate in candidates:
        if candidate in lowered:
            return lowered[candidate]
    return ""


@router.get("/classes/{class_id}/students", response_model=list[StudentOut])
def get_class_roster(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[StudentOut]:
    """List enrolled students for a class ordered by Sl. No. (roll_no)."""
    _ensure_class_access(db, class_id, current_user)
    rows = db.execute(
        select(Student, Enrollment.roll_no)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .where(Enrollment.class_id == class_id, Enrollment.is_active.is_(True))
        .order_by(Enrollment.roll_no)
    ).all()
    return [
        StudentOut(
            id=student.id,
            usn=student.usn,
            name=student.name,
            department_id=student.department_id,
            roll_no=roll_no,
        )
        for student, roll_no in rows
    ]


@router.post("/classes/{class_id}/import-csv", response_model=RosterImportResult)
async def import_roster_csv(
    class_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> RosterImportResult:
    """
    Import or update a class roster from CSV (admin only).
    Accepted columns: `sl_no` / `roll_no` / `Sl. No.`, `usn` / `USN`, `name` / `Name`.
    """
    cls = db.get(ClassSection, class_id)
    if cls is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class section not found")

    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file is empty or missing headers")

    imported_count = 0
    created_students = 0
    updated_students = 0
    errors: list[str] = []

    for idx, row in enumerate(reader, start=2):
        sl_str = _pick_col(row, ("sl_no", "sl. no.", "sl no", "roll_no", "roll no", "slno"))
        usn = _pick_col(row, ("usn", "register_no", "reg_no")).upper()
        name = _pick_col(row, ("name", "student_name", "student name", "full_name"))

        if not usn or not name:
            errors.append(f"Row {idx}: missing USN or Name")
            continue
        if not USN_PATTERN.match(usn):
            errors.append(f"Row {idx}: invalid USN format '{usn}'")
            continue

        try:
            roll_no = int(sl_str) if sl_str else (imported_count + 1)
            if roll_no <= 0:
                raise ValueError
        except ValueError:
            errors.append(f"Row {idx}: invalid Sl. No. '{sl_str}'")
            continue

        student = db.scalar(select(Student).where(Student.usn == usn))
        if student is None:
            student = Student(usn=usn, name=name, department_id=cls.department_id)
            db.add(student)
            db.flush()
            created_students += 1
        elif student.name != name:
            student.name = name
            updated_students += 1

        enrollment = db.scalar(
            select(Enrollment).where(
                Enrollment.class_id == class_id,
                Enrollment.student_id == student.id,
            )
        )
        # Ensure roll_no is not colliding with another student in the same class
        colliding = db.scalar(
            select(Enrollment).where(
                Enrollment.class_id == class_id,
                Enrollment.roll_no == roll_no,
                Enrollment.student_id != student.id,
            )
        )
        if colliding is not None:
            errors.append(f"Row {idx}: Sl. No. {roll_no} already assigned to another student")
            continue

        if enrollment is None:
            db.add(Enrollment(student_id=student.id, class_id=class_id, roll_no=roll_no, is_active=True))
        else:
            enrollment.roll_no = roll_no
            enrollment.is_active = True

        imported_count += 1

    log_audit(
        db,
        "ROSTER_IMPORTED",
        user_id=admin.id,
        details={
            "class_id": class_id,
            "imported_count": imported_count,
            "created_students": created_students,
            "errors": len(errors),
        },
    )
    db.commit()

    return RosterImportResult(
        class_id=class_id,
        imported_count=imported_count,
        created_students=created_students,
        updated_students=updated_students,
        errors=errors,
    )
