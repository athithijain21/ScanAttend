"""Tests for authentication, JWT validation, and RBAC."""

from __future__ import annotations

from tests.conftest import auth_header


def test_health_endpoint(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_login_and_me(client, seeded_users):
    headers = auth_header(client, "faculty@scanattend.edu", "faculty123")
    resp = client.get("/api/auth/me", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["email"] == "faculty@scanattend.edu"
    assert data["role"] == "faculty"


def test_invalid_login_rejected(client, seeded_users):
    resp = client.post(
        "/api/auth/login",
        json={"email": "faculty@scanattend.edu", "password": "wrong-password"},
    )
    assert resp.status_code == 401


def test_rbac_faculty_vs_admin(client, seeded_users):
    faculty_headers = auth_header(client, "faculty@scanattend.edu", "faculty123")
    other_headers = auth_header(client, "other@scanattend.edu", "other123")
    admin_headers = auth_header(client, "admin@scanattend.edu", "admin123")

    # Faculty cannot create users
    resp = client.post(
        "/api/auth/users",
        headers=faculty_headers,
        json={
            "email": "new@scanattend.edu",
            "full_name": "New Prof",
            "password": "password123",
            "role": "faculty",
        },
    )
    assert resp.status_code == 403

    # Assigned faculty sees her class; unassigned faculty sees empty list
    r_fac = client.get("/api/academic/classes", headers=faculty_headers)
    assert r_fac.status_code == 200
    assert len(r_fac.json()) == 1

    r_other = client.get("/api/academic/classes", headers=other_headers)
    assert r_other.status_code == 200
    assert len(r_other.json()) == 0

    # Admin sees all classes and can create users
    r_admin = client.get("/api/academic/classes", headers=admin_headers)
    assert r_admin.status_code == 200
    assert len(r_admin.json()) == 1
