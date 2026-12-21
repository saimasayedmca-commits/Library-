"""Tests for Student & Member Management (TEST 1, Barcode lookup, Duplicates, Safe Delete)."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from database.connection import session_scope
from database.models import AcademicYear, Course, Membership, Semester
from services.student_service import (
    create_student,
    delete_student_safely,
    lookup_student_by_barcode,
    search_students,
)


def _get_course_id(code: str) -> int:
    with session_scope() as s:
        return s.scalar(select(Course.id).where(Course.code == code))


def _get_default_ids():
    with session_scope() as s:
        ay = s.scalar(select(AcademicYear.id).where(AcademicYear.is_current == True))
        mem = s.scalar(select(Membership.id).where(Membership.name == "Regular Student"))
        return ay, mem


def test_register_mca_student_and_barcode_lookup(isolated_env):
    """TEST 1: Register an MCA student and verify course, semester, and barcode lookup."""
    admin = isolated_env["admin"]
    mca_id = _get_course_id("MCA")
    ay_id, mem_id = _get_default_ids()
    with session_scope() as s:
        sem1_id = s.scalar(select(Semester.id).where(Semester.course_id == mca_id, Semester.semester_number == 1))

    stu = create_student(
        admin,
        student_id="STU-MCA-001",
        roll_number="26MCA001",
        full_name="Aarav Sharma",
        course_id=mca_id,
        semester_id=sem1_id,
        academic_year_id=ay_id,
        membership_id=mem_id,
        admission_year=2026,
        email="aarav@college.edu",
        phone="9876543210",
        barcode_value="CLG-STU-1001",
    )
    assert stu.course.code == "MCA"
    assert stu.barcode == "CLG-STU-1001"

    found = lookup_student_by_barcode("CLG-STU-1001")
    assert found is not None
    assert found.full_name == "Aarav Sharma"
    assert found.course.code == "MCA"

    assert lookup_student_by_barcode("NON-EXISTENT-BC") is None

    # Duplicate student_id or barcode must be rejected (TEST 14)
    with pytest.raises(ValueError, match="already exists"):
        create_student(
            admin,
            student_id="STU-MCA-001",
            roll_number="26MCA002",
            full_name="Duplicate",
            course_id=mca_id,
            semester_id=sem1_id,
            academic_year_id=ay_id,
            membership_id=mem_id,
            admission_year=2026,
        )

    with pytest.raises(ValueError, match="already assigned"):
        create_student(
            admin,
            student_id="STU-MCA-002",
            roll_number="26MCA002",
            full_name="Dup Barcode",
            course_id=mca_id,
            semester_id=sem1_id,
            academic_year_id=ay_id,
            membership_id=mem_id,
            admission_year=2026,
            barcode_value="CLG-STU-1001",
        )

    assert len(search_students(course_id=mca_id)) == 1
    delete_student_safely(admin, stu.id)
    assert len(search_students(course_id=mca_id)) == 0
