"""Tests for roster CSV import, validation, and RBAC."""

from __future__ import annotations

from tests.conftest import auth_header


def test_roster_csv_import_and_read(client, seeded_users):
    admin_headers = auth_header(client, "admin@scanattend.edu", "admin123")
    faculty_headers = auth_header(client, "faculty@scanattend.edu", "faculty123")
    other_headers = auth_header(client, "other@scanattend.edu", "other123")
    class_id = seeded_users["class_section"].id

    csv_content = (
        "Sl. No.,USN,Name\n"
        "1,4SO24CB001,Aarav Sharma\n"
        "2,4SO24CB002,Diya Nair\n"
        "3,INVALID!,Bad Student\n"
        "4,4SO24CB039,Rohan Kulkarni\n"
    )

    # Faculty cannot import rosters (admin only)
    r_forbidden = client.post(
        f"/api/roster/classes/{class_id}/import-csv",
        headers=faculty_headers,
        files={"file": ("roster.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert r_forbidden.status_code == 403

    # Admin imports CSV
    resp = client.post(
        f"/api/roster/classes/{class_id}/import-csv",
        headers=admin_headers,
        files={"file": ("roster.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["imported_count"] == 3
    assert body["created_students"] == 3
    assert len(body["errors"]) == 1

    # Assigned faculty can view the class roster
    r_list = client.get(f"/api/roster/classes/{class_id}/students", headers=faculty_headers)
    assert r_list.status_code == 200
    students = r_list.json()
    assert len(students) == 3
    assert [s["usn"] for s in students] == ["4SO24CB001", "4SO24CB002", "4SO24CB039"]

    # Unassigned faculty cannot view the class roster
    r_other = client.get(f"/api/roster/classes/{class_id}/students", headers=other_headers)
    assert r_other.status_code == 403
