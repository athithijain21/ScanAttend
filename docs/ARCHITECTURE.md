# ScanAttend Architecture & Design

## Overview
ScanAttend digitizes paper attendance sheets (columns: `Sl. No. | Name | USN | Mark`) into structured attendance records, flags low-confidence/ambiguous/blank/overwritten marks for rapid faculty verification, and exports or uploads verified attendance to the Continuo portal.

## System Pipeline

```mermaid
flowchart LR
    A["Faculty App (PWA)<br/>Camera / File Upload"] --> B["Image Preprocessing<br/>Auto-crop, Deskew, Shadow Removal,<br/>Quality Score"]
    B -->|Quality Rejected| A
    B -->|Quality OK / Warning| C["Table Grid Detection<br/>Morphological Lines + Contours<br/>Row & Cell Extraction"]
    C --> D["Mark Classifier (PyTorch CNN)<br/>Classes: P, AB, BLANK, UNCLEAR"]
    D --> E{"Confidence >= 0.85<br/>and Clear Mark<br/>and Roster Matched?"}
    E -->|Yes| F["Auto-Read Record<br/>(source = auto)"]
    E -->|No| G["Faculty Verification Queue<br/>Cropped Cell + Student + 1-Tap P/AB"]
    G --> H["Verified Record<br/>(source = verified)"]
    F --> I["Final Review & Summary<br/>Duplicate Check + Override Support"]
    H --> I
    I -->|Faculty Presses Submit| J["ContinuoUploader Adapter<br/>FileExportUploader (XLSX/CSV) / HttpApiUploader"]
```

## Database Schema

```mermaid
erDiagram
    departments ||--o{ users : belongs_to
    departments ||--o{ classes_sections : has
    departments ||--o{ subjects : offers
    departments ||--o{ students : belongs_to
    users ||--o{ classes_sections : advises
    users ||--o{ subjects : teaches
    users ||--o{ attendance_sessions : conducts
    classes_sections ||--o{ subjects : has
    classes_sections ||--o{ enrollments : contains
    students ||--o{ enrollments : enrolled_in
    classes_sections ||--o{ attendance_sessions : for_class
    subjects ||--o{ attendance_sessions : for_subject
    attendance_sessions ||--o{ uploaded_images : has_pages
    attendance_sessions ||--o{ attendance_records : has_records
    students ||--o{ attendance_records : recorded_for
    users ||--o{ audit_logs : performs
    attendance_sessions ||--o{ audit_logs : logs
```

### Tables
- `departments`: Academic departments (`code`, `name`).
- `users`: Faculty and Admin accounts (`email`, `full_name`, `hashed_password`, `role`, `department_id`).
- `classes_sections`: Class/section metadata (`department_id`, `name`, `semester`, `academic_year`, `faculty_id`).
- `subjects`: Subject assigned to a class and faculty (`department_id`, `class_id`, `faculty_id`, `code`, `name`).
- `students`: Master student directory (`usn`, `name`, `department_id`).
- `enrollments`: Links `student_id` to `class_id` with `roll_no` (`Sl. No.`).
- `attendance_sessions`: Tracks each attendance capture session (`class_id`, `subject_id`, `faculty_id`, `session_date`, `status`, summary counts, `confidence_threshold`, `export_file_path`, `submitted_at`).
- `uploaded_images`: Tracks each uploaded page photo, quality metrics (`quality_score`, `blur_score`, `brightness_score`, `skew_angle`), and `expires_at` for retention cleanup.
- `attendance_records`: One row per student/detected row (`raw_prediction`, `status`, `source`, `confidence`, `flagged_reason`, `cell_image_path`, `bbox_json`, `match_method`, `match_mismatch`).
- `audit_logs`: Immutable trail of uploads, verifications, overrides, duplicate overwrites, exports, and cleanup runs.

## Design Assumptions
1. **Sheet Layout**: Printed table with columns `Sl. No. | Name | USN | Mark` (or multi-date columns where the rightmost/active mark column is extracted; configurable column index).
2. **Row Matching**: Primary match uses `Sl. No.` mapped to `enrollments.roll_no`; when printed text OCR (optional/synthetic/Tesseract) supplies `USN` or `Name`, RapidFuzz verifies consistency and flags mismatches.
3. **Continuo Integration**: Since Continuo's private HTTP API contract is not publicly documented, `ContinuoUploader` defines an abstract interface with a fully working `FileExportUploader` (Excel `.xlsx` and `.csv` in configurable column mapping) and a ready-to-configure `HttpApiUploader` stub with retry/status reporting.
4. **Retention**: Raw uploaded images receive an `expires_at` timestamp (`IMAGE_RETENTION_DAYS`, default 30) and are purged via a cleanup service/endpoint while keeping anonymized/verified cell crops only when opted in for ML fine-tuning.
