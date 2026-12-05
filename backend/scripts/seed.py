"""Seed demo faculty/admin accounts, a 60-student CSBS class, subjects, and 4 sample attendance sheets."""

from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
for p in (str(BACKEND_DIR), str(PROJECT_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sqlalchemy import select  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import ClassSection, Department, Enrollment, Student, Subject, User  # noqa: E402
from app.security import hash_password  # noqa: E402
from ml.sheet_generator import SheetRowSpec, render_attendance_sheet  # noqa: E402


FIRST_NAMES = [
    "Aarav", "Aditi", "Akshay", "Ananya", "Arjun", "Bhavana", "Chetan", "Deepika",
    "Dev", "Diya", "Gaurav", "Harshita", "Ishaan", "Janavi", "Karthik", "Kavya",
    "Lakshmi", "Manoj", "Meera", "Nikhil", "Nisha", "Pranav", "Priya", "Rahul",
    "Rakshith", "Rohan", "Sahana", "Sanjay", "Shreya", "Siddharth",
]
LAST_NAMES = [
    "Sharma", "Nair", "Kulkarni", "Rao", "Bhat", "Hegde", "Patil", "Desai",
    "Shetty", "Kamath", "Pai", "Menon", "Gowda", "Joshi", "Verma", "Reddy",
]


def generate_student_name(idx: int) -> str:
    return f"{FIRST_NAMES[(idx - 1) % len(FIRST_NAMES)]} {LAST_NAMES[((idx - 1) * 3) % len(LAST_NAMES)]}"


def seed_database() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        dept = db.scalar(select(Department).where(Department.code == "CSBS"))
        if dept is None:
            dept = Department(code="CSBS", name="Computer Science & Business Systems")
            db.add(dept)
            db.flush()

        admin = db.scalar(select(User).where(User.email == "admin@scanattend.edu"))
        if admin is None:
            admin = User(
                email="admin@scanattend.edu",
                full_name="Dr. Suresh Shetty (Admin)",
                hashed_password=hash_password("admin123"),
                role="admin",
                department_id=dept.id,
            )
            db.add(admin)

        faculty = db.scalar(select(User).where(User.email == "faculty@scanattend.edu"))
        if faculty is None:
            faculty = User(
                email="faculty@scanattend.edu",
                full_name="Prof. Asha Rao",
                hashed_password=hash_password("faculty123"),
                role="faculty",
                department_id=dept.id,
            )
            db.add(faculty)
        db.flush()

        cls = db.scalar(select(ClassSection).where(ClassSection.name == "4th Sem CSBS - A"))
        if cls is None:
            cls = ClassSection(
                department_id=dept.id,
                name="4th Sem CSBS - A",
                semester=4,
                academic_year="2025-26",
                faculty_id=faculty.id,
            )
            db.add(cls)
            db.flush()

        subjects_data = [
            ("24CB401", "Software Engineering"),
            ("24CB402", "Machine Learning & Vision"),
            ("24CB403", "Database Management Systems"),
        ]
        for code, name in subjects_data:
            exists = db.scalar(
                select(Subject).where(Subject.class_id == cls.id, Subject.code == code)
            )
            if exists is None:
                db.add(
                    Subject(
                        department_id=dept.id,
                        class_id=cls.id,
                        faculty_id=faculty.id,
                        code=code,
                        name=name,
                    )
                )

        # Create 60 students (4SO24CB001 .. 4SO24CB060)
        students_spec: list[tuple[int, str, str]] = []
        for roll_no in range(1, 61):
            usn = f"4SO24CB{roll_no:03d}"
            name = generate_student_name(roll_no)
            students_spec.append((roll_no, usn, name))

            st = db.scalar(select(Student).where(Student.usn == usn))
            if st is None:
                st = Student(usn=usn, name=name, department_id=dept.id)
                db.add(st)
                db.flush()

            enr = db.scalar(
                select(Enrollment).where(Enrollment.class_id == cls.id, Enrollment.student_id == st.id)
            )
            if enr is None:
                db.add(Enrollment(student_id=st.id, class_id=cls.id, roll_no=roll_no, is_active=True))

        db.commit()
    finally:
        db.close()

    # Write sample CSV roster + 4 sample attendance sheets under sample_data/
    sample_dir = PROJECT_ROOT / "sample_data"
    sample_dir.mkdir(parents=True, exist_ok=True)

    csv_path = sample_dir / "roster_csbs_60.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Sl. No.", "USN", "Name"])
        writer.writerows(students_spec)

    rng = random.Random(42)

    def make_rows(start: int, end: int, messy_indices: set[int], blank_indices: set[int]) -> list[SheetRowSpec]:
        out: list[SheetRowSpec] = []
        for roll_no, usn, name in students_spec[start - 1 : end]:
            if roll_no in messy_indices:
                mark = "UNCLEAR"
            elif roll_no in blank_indices:
                mark = "BLANK"
            else:
                mark = "AB" if rng.random() < 0.18 else "P"
            out.append(SheetRowSpec(roll_no, name, usn, mark))
        return out

    # Sheet 1 & 2: Full 60-student section across 2 pages (with messy & blank cells)
    page1_rows = make_rows(1, 30, messy_indices={6, 19}, blank_indices={14})
    page2_rows = make_rows(31, 60, messy_indices={39, 52}, blank_indices={45})
    render_attendance_sheet(
        page1_rows,
        subtitle="4th Sem CSBS - A | 24CB401 Software Engineering | Page 1 (1-30)",
        seed=101,
        skew_deg=2.2,
        add_shadow=True,
        output_path=sample_dir / "sheet_60_page1.png",
    )
    render_attendance_sheet(
        page2_rows,
        subtitle="4th Sem CSBS - A | 24CB401 Software Engineering | Page 2 (31-60)",
        seed=102,
        skew_deg=-1.8,
        add_shadow=True,
        output_path=sample_dir / "sheet_60_page2.png",
    )

    # Sheet 3: Single-page 20-student messy/skewed sheet
    messy_rows = make_rows(1, 20, messy_indices={3, 7, 12, 18}, blank_indices={9, 15})
    render_attendance_sheet(
        messy_rows,
        subtitle="4th Sem CSBS - A | 24CB402 Machine Learning | Skewed & Messy Sample",
        seed=203,
        skew_deg=5.5,
        add_shadow=True,
        output_path=sample_dir / "sheet_messy_skewed.png",
    )

    # Sheet 4: Multi-date column sheet (rightmost column is active date)
    multidate_rows = make_rows(1, 25, messy_indices={5, 17}, blank_indices={11})
    render_attendance_sheet(
        multidate_rows,
        subtitle="4th Sem CSBS - A | 24CB403 DBMS | Multi-Date Format",
        seed=304,
        multi_date_cols=3,
        output_path=sample_dir / "sheet_multidate_sample.png",
    )

    print(f"Seeded DB and generated sample roster + 4 attendance sheets in {sample_dir}")


if __name__ == "__main__":
    seed_database()
