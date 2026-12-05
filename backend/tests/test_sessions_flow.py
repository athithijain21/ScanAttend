"""End-to-end backend tests for scanning, verification, overrides, duplicate protection, and exports."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import openpyxl

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.sheet_generator import SheetRowSpec, render_attendance_sheet  # noqa: E402
from tests.conftest import auth_header  # noqa: E402


def _import_10_students(client, admin_headers, class_id: int) -> list[SheetRowSpec]:
    lines = ["Sl. No.,USN,Name"]
    specs: list[SheetRowSpec] = []
    for i in range(1, 11):
        usn = f"4SO24CB{i:03d}"
        name = f"Student {i}"
        lines.append(f"{i},{usn},{name}")
        mark = "UNCLEAR" if i == 4 else ("BLANK" if i == 8 else ("AB" if i % 3 == 0 else "P"))
        specs.append(SheetRowSpec(i, name, usn, mark))

    resp = client.post(
        f"/api/roster/classes/{class_id}/import-csv",
        headers=admin_headers,
        files={"file": ("roster.csv", "\n".join(lines).encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 200
    assert resp.json()["imported_count"] == 10
    return specs


def test_full_scan_verify_override_and_export_flow(client, seeded_users):
    admin_headers = auth_header(client, "admin@scanattend.edu", "admin123")
    faculty_headers = auth_header(client, "faculty@scanattend.edu", "faculty123")
    class_id = seeded_users["class_section"].id
    subject_id = seeded_users["subject"].id

    specs = _import_10_students(client, admin_headers, class_id)
    sheet_img = render_attendance_sheet(specs, seed=55)
    ok, buf = cv2.imencode(".png", sheet_img)
    assert ok

    # 1. Create session
    r_create = client.post(
        "/api/sessions",
        headers=faculty_headers,
        json={"class_id": class_id, "subject_id": subject_id, "session_date": "2026-12-05"},
    )
    assert r_create.status_code == 201
    session_id = r_create.json()["id"]

    # 2. Scan sheet
    r_scan = client.post(
        f"/api/sessions/{session_id}/scan",
        headers=faculty_headers,
        files=[("files", ("page1.png", buf.tobytes(), "image/png"))],
    )
    assert r_scan.status_code == 200, r_scan.text
    detail = r_scan.json()
    assert detail["total_students"] == 10
    assert detail["flagged_count"] >= 2  # at least row 4 UNCLEAR and row 8 BLANK
    assert detail["status"] == "needs_verification"

    # Cannot submit while flagged marks remain
    r_early_submit = client.post(
        f"/api/export/sessions/{session_id}/submit",
        headers=faculty_headers,
        json={"uploader_mode": "file_export", "export_format": "xlsx"},
    )
    assert r_early_submit.status_code == 409

    # 3. Verify all flagged records
    flagged = [r for r in detail["records"] if r["status"] == "FLAGGED"]
    for rec in flagged:
        r_ver = client.patch(
            f"/api/sessions/{session_id}/records/{rec['id']}",
            headers=faculty_headers,
            json={"status": "AB" if rec["roll_no"] == 8 else "P"},
        )
        assert r_ver.status_code == 200
        assert r_ver.json()["source"] == "verified"

    # Override one auto-read record (manual override)
    auto_rec = next(r for r in detail["records"] if r["status"] in ("P", "AB"))
    new_mark = "AB" if auto_rec["status"] == "P" else "P"
    r_ovr = client.patch(
        f"/api/sessions/{session_id}/records/{auto_rec['id']}",
        headers=faculty_headers,
        json={"status": new_mark},
    )
    assert r_ovr.status_code == 200
    assert r_ovr.json()["source"] == "manual"

    # 4. Submit & export Excel
    r_submit = client.post(
        f"/api/export/sessions/{session_id}/submit",
        headers=faculty_headers,
        json={"uploader_mode": "file_export", "export_format": "xlsx"},
    )
    assert r_submit.status_code == 200, r_submit.text
    exp = r_submit.json()
    assert exp["success"] is True
    assert exp["download_url"]

    # Download exported Excel and verify contents
    token = faculty_headers["Authorization"].split(" ")[1]
    r_dl = client.get(f"{exp['download_url']}?token={token}")
    assert r_dl.status_code == 200
    wb = openpyxl.load_workbook(filename=Path(client.get(f"/api/sessions/{session_id}", headers=faculty_headers).json()["export_file_path"]))
    ws = wb.active
    assert ws.cell(row=3, column=2).value == "USN"
    assert ws.max_row == 13  # 2 banner + 1 header + 10 students

    # 5. Re-export as CSV
    r_csv = client.post(
        f"/api/export/sessions/{session_id}/re-export?export_format=csv",
        headers=faculty_headers,
    )
    assert r_csv.status_code == 200
    assert r_csv.json()["filename"].endswith(".csv")

    # 6. Duplicate session protection for same class + subject + date
    r_dup = client.post(
        "/api/sessions",
        headers=faculty_headers,
        json={"class_id": class_id, "subject_id": subject_id, "session_date": "2026-12-05"},
    )
    assert r_dup.status_code == 409

    # Overwrite allowed when explicitly requested
    r_dup_ok = client.post(
        "/api/sessions",
        headers=faculty_headers,
        json={
            "class_id": class_id,
            "subject_id": subject_id,
            "session_date": "2026-12-05",
            "allow_overwrite": True,
        },
    )
    assert r_dup_ok.status_code == 201
