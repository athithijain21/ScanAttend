"""SQLAlchemy ORM models matching the ScanAttend schema."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    users: Mapped[list[User]] = relationship(back_populates="department")
    classes: Mapped[list[ClassSection]] = relationship(back_populates="department")
    subjects: Mapped[list[Subject]] = relationship(back_populates="department")
    students: Mapped[list[Student]] = relationship(back_populates="department")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="faculty")  # faculty | admin
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    department: Mapped[Department | None] = relationship(back_populates="users")
    advised_classes: Mapped[list[ClassSection]] = relationship(back_populates="faculty")
    taught_subjects: Mapped[list[Subject]] = relationship(back_populates="faculty")


class ClassSection(Base):
    __tablename__ = "classes_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    semester: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    academic_year: Mapped[str] = mapped_column(String(20), nullable=False, default="2025-26")
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    department: Mapped[Department] = relationship(back_populates="classes")
    faculty: Mapped[User | None] = relationship(back_populates="advised_classes")
    subjects: Mapped[list[Subject]] = relationship(back_populates="class_section")
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="class_section", cascade="all, delete-orphan"
    )


class Subject(Base):
    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes_sections.id"), nullable=False)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    department: Mapped[Department] = relationship(back_populates="subjects")
    class_section: Mapped[ClassSection] = relationship(back_populates="subjects")
    faculty: Mapped[User] = relationship(back_populates="taught_subjects")


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    usn: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    department: Mapped[Department] = relationship(back_populates="students")
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )


class Enrollment(Base):
    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "class_id", name="uq_student_class"),
        UniqueConstraint("class_id", "roll_no", name="uq_class_roll_no"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), nullable=False)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes_sections.id"), nullable=False)
    roll_no: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    student: Mapped[Student] = relationship(back_populates="enrollments")
    class_section: Mapped[ClassSection] = relationship(back_populates="enrollments")


class AttendanceSession(Base):
    __tablename__ = "attendance_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes_sections.id"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"), nullable=False)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft"
    )  # draft | processing | needs_verification | ready | submitted | superseded | export_failed
    confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.85)

    total_students: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    present_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    absent_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    auto_read_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verified_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    flagged_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    continuo_mode: Mapped[str] = mapped_column(String(30), nullable=False, default="file_export")
    export_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    export_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    class_section: Mapped[ClassSection] = relationship()
    subject: Mapped[Subject] = relationship()
    faculty: Mapped[User] = relationship()
    uploaded_images: Mapped[list[UploadedImage]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    records: Mapped[list[AttendanceRecord]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class UploadedImage(Base):
    __tablename__ = "uploaded_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("attendance_sessions.id"), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    processed_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    blur_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    brightness_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    skew_angle: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quality_status: Mapped[str] = mapped_column(String(20), nullable=False, default="ok")
    quality_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    rows_detected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    session: Mapped[AttendanceSession] = relationship(back_populates="uploaded_images")


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("attendance_sessions.id"), nullable=False)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id"), nullable=True)

    sl_no_detected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usn_detected: Mapped[str | None] = mapped_column(String(50), nullable=True)
    name_detected: Mapped[str | None] = mapped_column(String(150), nullable=True)
    match_score: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    match_method: Mapped[str] = mapped_column(String(30), nullable=False, default="sl_no")
    match_mismatch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    raw_prediction: Mapped[str] = mapped_column(String(30), nullable=False, default="BLANK")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="FLAGGED")  # P | AB | FLAGGED
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="auto")  # auto | verified | manual
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    flagged_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)

    cell_image_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    bbox_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    session: Mapped[AttendanceSession] = relationship(back_populates="records")
    student: Mapped[Student | None] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("attendance_sessions.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
