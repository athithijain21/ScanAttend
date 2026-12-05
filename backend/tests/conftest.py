"""Pytest fixtures for ScanAttend backend tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Ensure test storage and config are isolated before importing app
TEST_TMP = Path(__file__).resolve().parent / ".test_tmp"
TEST_TMP.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-jwt-32bytes-minimum")
os.environ.setdefault("STORAGE_DIR", str(TEST_TMP / "storage"))
os.environ.setdefault("CONTINUO_EXPORT_DIR", str(TEST_TMP / "exports"))
os.environ.setdefault("RATE_LIMIT_REQUESTS", "10000")

from app.database import Base, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import ClassSection, Department, Subject, User  # noqa: E402
from app.security import hash_password  # noqa: E402


@pytest.fixture()
def db_session(tmp_path: Path) -> Session:
    db_file = tmp_path / "test.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session):
    app = create_app()

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def seeded_users(db_session: Session) -> dict:
    dept = Department(code="CSBS", name="Computer Science & Business Systems")
    db_session.add(dept)
    db_session.flush()

    admin = User(
        email="admin@scanattend.edu",
        full_name="Dr. Admin",
        hashed_password=hash_password("admin123"),
        role="admin",
        department_id=dept.id,
    )
    faculty = User(
        email="faculty@scanattend.edu",
        full_name="Prof. Asha Rao",
        hashed_password=hash_password("faculty123"),
        role="faculty",
        department_id=dept.id,
    )
    other_faculty = User(
        email="other@scanattend.edu",
        full_name="Prof. Vikram",
        hashed_password=hash_password("other123"),
        role="faculty",
        department_id=dept.id,
    )
    db_session.add_all([admin, faculty, other_faculty])
    db_session.flush()

    cls = ClassSection(
        department_id=dept.id,
        name="4th Sem CSBS - A",
        semester=4,
        academic_year="2025-26",
        faculty_id=faculty.id,
    )
    db_session.add(cls)
    db_session.flush()

    subj = Subject(
        department_id=dept.id,
        class_id=cls.id,
        faculty_id=faculty.id,
        code="24CB401",
        name="Software Engineering",
    )
    db_session.add(subj)
    db_session.commit()

    return {
        "department": dept,
        "admin": admin,
        "faculty": faculty,
        "other_faculty": other_faculty,
        "class_section": cls,
        "subject": subj,
    }


def auth_header(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
