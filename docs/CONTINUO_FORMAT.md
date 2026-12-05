# Continuo Export & Upload Format

ScanAttend isolates portal integration behind `ContinuoUploader` (`backend/app/services/continuo.py`).

## Configurable Column Mapping
Configured in `Settings.CONTINUO_FORMAT_CONFIG` (`backend/app/config.py`):

| Column Order | Source Field | Default Header | Example |
|---|---|---|---|
| 1 | `sl_no` | `Sl. No.` | `39` |
| 2 | `usn` | `USN` | `4SO24CB039` |
| 3 | `student_name` | `Student Name` | `Rohan Kulkarni` |
| 4 | `subject_code` | `Subject Code` | `24CB401` |
| 5 | `session_date` | `Date` | `2026-12-05` |
| 6 | `status` | `Attendance Status` | `P` or `AB` |
| 7 | `source` | `Verification Source` | `auto` / `verified` / `manual` |

## Adapters
1. **`FileExportUploader` (default)**: Generates formatted `.xlsx` (with header banner and styled columns) or `.csv` in `CONTINUO_EXPORT_DIR`.
2. **`HttpApiUploader` (configurable portal adapter)**: Sends a JSON bulk payload to `{CONTINUO_API_BASE_URL}/attendance/bulk` using `Authorization: Bearer {CONTINUO_API_TOKEN}`. If unconfigured or unreachable, it returns a clear failure message and preserves the session so faculty can download Excel/CSV instead.
