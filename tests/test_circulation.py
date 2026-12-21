"""
Tests for Cross-Course Issue, Restricted Access Policies, Barcode Scanning, Return Availability,
Duplicate Active Issue Prevention, Renewals, and Reservations (TEST 3, 4, 5, 6, 14).
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from database.connection import session_scope
from database.models import AcademicYear, Category, Course, Membership
from services.book_service import create_book_title_with_copies, lookup_copy_by_barcode
from services.circulation_service import issue_book, renew_book, return_book
from services.reservation_service import create_reservation
from services.student_service import create_student, delete_student_safely


def _setup_mca_and_puc(admin):
    with session_scope() as s:
        mca_id = s.scalar(select(Course.id).where(Course.code == "MCA"))
        puc_id = s.scalar(select(Course.id).where(Course.code == "PUC"))
        bba_id = s.scalar(select(Course.id).where(Course.code == "BBA"))
        cat_id = s.scalar(select(Category.id).limit(1))
        ay_id = s.scalar(select(AcademicYear.id).where(AcademicYear.is_current == True))
        mem_id = s.scalar(select(Membership.id).where(Membership.name == "Regular Student"))

    mca_stu = create_student(
        admin,
        student_id="MCA-101",
        roll_number="26MCA101",
        full_name="Priya Nair",
        course_id=mca_id,
        semester_id=None,
        academic_year_id=ay_id,
        membership_id=mem_id,
        admission_year=2026,
        email="priya@college.edu",
        barcode_value="STU-BC-MCA101",
    )
    return mca_stu, mca_id, puc_id, bba_id, cat_id


def test_cross_course_issue_return_and_restrictions(isolated_env):
    """TEST 3, 4, 5, 6, 14: Issue PUC All-Courses book to MCA student, block restricted PUC book, return & verify."""
    admin = isolated_env["admin"]
    mca_stu, mca_id, puc_id, bba_id, cat_id = _setup_mca_and_puc(admin)

    # TEST 2 + 3 + 5: PUC book with ALL_COURSES issued by scanning student barcode + book barcode
    _, open_copies = create_book_title_with_copies(
        admin,
        title="PUC Basic Mathematics",
        author_name="R.D. Sharma",
        category_id=cat_id,
        course_collection_id=puc_id,
        access_policy_code="ALL_COURSES",
        num_copies=1,
        explicit_barcode="BK-PUC-OPEN",
    )

    tx = issue_book(admin, student_identifier="STU-BC-MCA101", book_barcode="BK-PUC-OPEN")
    assert tx.status == "Issued"
    assert tx.student.course.code == "MCA"
    assert lookup_copy_by_barcode("BK-PUC-OPEN")["copy"].status == "Issued"

    # Cannot delete student with active loan
    with pytest.raises(ValueError, match="active issued books"):
        delete_student_safely(admin, mca_stu.id)

    # Cannot issue already issued physical copy again (TEST 14)
    with pytest.raises(ValueError, match="already issued"):
        issue_book(admin, student_identifier="STU-BC-MCA101", book_barcode="BK-PUC-OPEN")

    # Renew book extends due date
    old_due = tx.due_date
    renewed = renew_book(admin, issue_transaction_id=tx.id, extra_days=7)
    assert renewed.renewal_count == 1
    assert renewed.due_date > old_due

    # TEST 4: Restricted PUC books (OWN_COURSE_ONLY and SELECTED_COURSES excluding MCA)
    create_book_title_with_copies(
        admin,
        title="PUC Restricted Lab Manual",
        author_name="Dept of Physics",
        category_id=cat_id,
        course_collection_id=puc_id,
        access_policy_code="OWN_COURSE_ONLY",
        num_copies=1,
        explicit_barcode="BK-PUC-OWN",
    )
    with pytest.raises(ValueError, match="Access denied"):
        issue_book(admin, student_identifier="STU-BC-MCA101", book_barcode="BK-PUC-OWN")

    create_book_title_with_copies(
        admin,
        title="PUC & BBA Special Guide",
        author_name="Faculty Board",
        category_id=cat_id,
        course_collection_id=puc_id,
        access_policy_code="SELECTED_COURSES",
        allowed_course_ids=[puc_id, bba_id],
        num_copies=1,
        explicit_barcode="BK-PUC-SEL",
    )
    with pytest.raises(ValueError, match="Access denied"):
        issue_book(admin, student_identifier="STU-BC-MCA101", book_barcode="BK-PUC-SEL")

    create_book_title_with_copies(
        admin,
        title="Encyclopedia Britannica Vol 1",
        author_name="Editors",
        category_id=cat_id,
        course_collection_id=None,
        access_policy_code="REFERENCE_ONLY",
        num_copies=1,
        explicit_barcode="BK-REF-001",
    )
    with pytest.raises(ValueError, match="Reference Only"):
        issue_book(admin, student_identifier="STU-BC-MCA101", book_barcode="BK-REF-001")

    # TEST 6: Return book and verify availability changes back to Available
    ret, fine_tx, _ = return_book(admin, book_barcode="BK-PUC-OPEN")
    assert ret.overdue_days == 0
    assert fine_tx is None
    assert lookup_copy_by_barcode("BK-PUC-OPEN")["copy"].status == "Available"


def test_reservation_promotion_on_return(isolated_env):
    admin = isolated_env["admin"]
    mca_stu, mca_id, puc_id, _, cat_id = _setup_mca_and_puc(admin)
    with session_scope() as s:
        ay_id = s.scalar(select(AcademicYear.id).where(AcademicYear.is_current == True))
        mem_id = s.scalar(select(Membership.id).where(Membership.name == "Regular Student"))
    stu2 = create_student(
        admin,
        student_id="MCA-102",
        roll_number="26MCA102",
        full_name="Rohan Das",
        course_id=mca_id,
        semester_id=None,
        academic_year_id=ay_id,
        membership_id=mem_id,
        admission_year=2026,
        barcode_value="STU-BC-MCA102",
    )

    bt, _ = create_book_title_with_copies(
        admin,
        title="Database Internals",
        author_name="Alex Petrov",
        category_id=cat_id,
        access_policy_code="ALL_COURSES",
        num_copies=1,
        explicit_barcode="BK-DB-001",
    )
    issue_book(admin, student_identifier="STU-BC-MCA101", book_barcode="BK-DB-001")
    res = create_reservation(admin, student_identifier="STU-BC-MCA102", book_title_id=bt.id)
    assert res.status == "Waiting"

    # Returning promotes reservation to Ready & holds copy as Reserved
    _, _, promoted = return_book(admin, book_barcode="BK-DB-001")
    assert promoted is not None
    assert promoted.id == res.id
    assert promoted.status == "Ready"
    assert lookup_copy_by_barcode("BK-DB-001")["copy"].status == "Reserved"

    # Original borrower cannot steal the reserved copy; stu2 can issue it
    with pytest.raises(ValueError, match="reserved"):
        issue_book(admin, student_identifier=mca_stu.barcode, book_barcode="BK-DB-001")
    tx2 = issue_book(admin, student_identifier=stu2.barcode, book_barcode="BK-DB-001")
    assert tx2.student_id == stu2.id
