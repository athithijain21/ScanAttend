"""Departments, classes/sections, and subjects endpoints with RBAC."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ClassSection, Department, Enrollment, Subject, User
from app.schemas import (
    ClassSectionCreate,
    ClassSectionOut,
    DepartmentCreate,
    DepartmentOut,
    SubjectCreate,
    SubjectOut,
)
from app.security import get_current_user, require_admin


router = APIRouter(prefix="/api/academic", tags=["academic"])


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[DepartmentOut]:
    rows = db.scalars(select(Department).order_by(Department.code)).all()
    return [DepartmentOut.model_validate(r) for r in rows]


@router.post("/departments", response_model=DepartmentOut, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> DepartmentOut:
    code = payload.code.strip().upper()
    if db.scalar(select(Department).where(Department.code == code)):
        raise HTTPException(status_code=409, detail="Department code already exists")
    dept = Department(code=code, name=payload.name.strip())
    db.add(dept)
    db.commit()
    db.refresh(dept)
    return DepartmentOut.model_validate(dept)


@router.get("/classes", response_model=list[ClassSectionOut])
def list_classes(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ClassSectionOut]:
    """Faculty see classes they advise or teach a subject in; admins see all classes."""
    stmt = select(ClassSection).order_by(ClassSection.id)
    if current_user.role != "admin":
        taught_class_ids = select(Subject.class_id).where(Subject.faculty_id == current_user.id)
        stmt = stmt.where(
            (ClassSection.faculty_id == current_user.id) | (ClassSection.id.in_(taught_class_ids))
        )
    classes = db.scalars(stmt).all()

    counts = dict(
        db.execute(
            select(Enrollment.class_id, func.count(Enrollment.id))
            .where(Enrollment.is_active.is_(True))
            .group_by(Enrollment.class_id)
        ).all()
    )
    return [
        ClassSectionOut(
            id=c.id,
            department_id=c.department_id,
            name=c.name,
            semester=c.semester,
            academic_year=c.academic_year,
            faculty_id=c.faculty_id,
            student_count=counts.get(c.id, 0),
        )
        for c in classes
    ]


@router.post("/classes", response_model=ClassSectionOut, status_code=status.HTTP_201_CREATED)
def create_class(
    payload: ClassSectionCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> ClassSectionOut:
    if not db.get(Department, payload.department_id):
        raise HTTPException(status_code=404, detail="Department not found")
    cls = ClassSection(
        department_id=payload.department_id,
        name=payload.name.strip(),
        semester=payload.semester,
        academic_year=payload.academic_year.strip(),
        faculty_id=payload.faculty_id,
    )
    db.add(cls)
    db.commit()
    db.refresh(cls)
    return ClassSectionOut(
        id=cls.id,
        department_id=cls.department_id,
        name=cls.name,
        semester=cls.semester,
        academic_year=cls.academic_year,
        faculty_id=cls.faculty_id,
        student_count=0,
    )


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(
    class_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SubjectOut]:
    """Faculty see subjects assigned to them; admins see all."""
    stmt = select(Subject).order_by(Subject.code)
    if current_user.role != "admin":
        stmt = stmt.where(Subject.faculty_id == current_user.id)
    if class_id is not None:
        stmt = stmt.where(Subject.class_id == class_id)
    subjects = db.scalars(stmt).all()
    class_names = {c.id: c.name for c in db.scalars(select(ClassSection)).all()}
    return [
        SubjectOut(
            id=s.id,
            department_id=s.department_id,
            class_id=s.class_id,
            faculty_id=s.faculty_id,
            code=s.code,
            name=s.name,
            class_name=class_names.get(s.class_id),
        )
        for s in subjects
    ]


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> SubjectOut:
    cls = db.get(ClassSection, payload.class_id)
    if not cls:
        raise HTTPException(status_code=404, detail="Class section not found")
    subj = Subject(
        department_id=payload.department_id,
        class_id=payload.class_id,
        faculty_id=payload.faculty_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
    )
    db.add(subj)
    db.commit()
    db.refresh(subj)
    return SubjectOut(
        id=subj.id,
        department_id=subj.department_id,
        class_id=subj.class_id,
        faculty_id=subj.faculty_id,
        code=subj.code,
        name=subj.name,
        class_name=cls.name,
    )
