"""Pydantic request and response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=4, max_length=128)


class UserCreate(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["faculty", "admin"] = "faculty"
    department_id: int | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str
    department_id: int | None
    is_active: bool
    created_at: datetime


class DepartmentCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    name: str = Field(..., min_length=2, max_length=120)


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


class ClassSectionCreate(BaseModel):
    department_id: int
    name: str = Field(..., min_length=2, max_length=120)
    semester: int = Field(default=1, ge=1, le=10)
    academic_year: str = Field(default="2025-26", max_length=20)
    faculty_id: int | None = None


class ClassSectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    department_id: int
    name: str
    semester: int
    academic_year: str
    faculty_id: int | None
    student_count: int = 0


class SubjectCreate(BaseModel):
    department_id: int
    class_id: int
    faculty_id: int
    code: str = Field(..., min_length=2, max_length=30)
    name: str = Field(..., min_length=2, max_length=150)


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    department_id: int
    class_id: int
    faculty_id: int
    code: str
    name: str
    class_name: str | None = None


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usn: str
    name: str
    department_id: int
    roll_no: int | None = None


class RosterImportResult(BaseModel):
    class_id: int
    imported_count: int
    created_students: int
    updated_students: int
    errors: list[str] = []


class SessionCreateRequest(BaseModel):
    class_id: int
    subject_id: int
    session_date: date
    confidence_threshold: float = Field(default=0.85, ge=0.5, le=0.99)
    allow_overwrite: bool = False


class UploadedImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    page_number: int
    original_filename: str
    image_url: str | None = None
    processed_url: str | None = None
    quality_score: float
    blur_score: float
    brightness_score: float
    skew_angle: float
    quality_status: str
    quality_message: str | None
    rows_detected: int
    created_at: datetime


class AttendanceRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    student_id: int | None
    roll_no: int | None = None
    student_usn: str | None = None
    student_name: str | None = None
    sl_no_detected: int | None
    usn_detected: str | None
    name_detected: str | None
    match_score: float
    match_method: str
    match_mismatch: bool
    raw_prediction: str
    status: str
    source: str
    confidence: float
    flagged_reason: str | None
    cell_image_url: str | None = None
    bbox: dict | None = None
    verified_at: datetime | None


class VerifyRecordRequest(BaseModel):
    status: Literal["P", "AB"]


class BulkVerifyRequest(BaseModel):
    updates: list[dict]


class SubmitSessionRequest(BaseModel):
    uploader_mode: Literal["file_export", "http_api"] = "file_export"
    export_format: Literal["xlsx", "csv"] = "xlsx"
    allow_overwrite: bool = False


class SessionSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    class_id: int
    class_name: str | None = None
    subject_id: int
    subject_code: str | None = None
    subject_name: str | None = None
    faculty_id: int
    session_date: date
    status: str
    confidence_threshold: float
    total_students: int
    present_count: int
    absent_count: int
    auto_read_count: int
    verified_count: int
    flagged_count: int
    continuo_mode: str
    export_file_path: str | None
    export_message: str | None
    submitted_at: datetime | None
    created_at: datetime


class SessionDetailOut(SessionSummaryOut):
    uploaded_images: list[UploadedImageOut] = []
    records: list[AttendanceRecordOut] = []


class ExportResponse(BaseModel):
    session_id: int
    success: bool
    mode: str
    message: str
    download_url: str | None = None
    filename: str | None = None
