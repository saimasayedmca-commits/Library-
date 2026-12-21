"""Tests for Overdue Fine Calculation, Partial/Full Payments, and Receipt PDF (TEST 7)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from database.connection import session_scope
from database.models import AcademicYear, Category, Course, Membership
from services.book_service import create_book_title_with_copies
from services.circulation_service import issue_book, return_book
from services.fine_service import (
    generate_payment_receipt_pdf,
    get_fine_summary_stats,
    list_fines,
    record_fine_payment,
)
from services.student_service import create_student


def test_overdue_fine_calculation_and_payments(isolated_env, tmp_path):
    """TEST 7: Verify overdue fine calculation (MCA = 3.00/day), non-erasure on return, and partial/full payment."""
    admin = isolated_env["admin"]
    with session_scope() as s:
        mca_id = s.scalar(select(Course.id).where(Course.code == "MCA"))
        cat_id = s.scalar(select(Category.id).limit(1))
        ay_id = s.scalar(select(AcademicYear.id).where(AcademicYear.is_current == True))
        mem_id = s.scalar(select(Membership.id).where(Membership.name == "Regular Student"))

    stu = create_student(
        admin,
        student_id="MCA-201",
        roll_number="26MCA201",
        full_name="Sneha Verma",
        course_id=mca_id,
        semester_id=None,
        academic_year_id=ay_id,
        membership_id=mem_id,
        admission_year=2026,
        barcode_value="STU-FINE-201",
    )
    create_book_title_with_copies(
        admin,
        title="Operating System Concepts",
        author_name="Silberschatz",
        category_id=cat_id,
        access_policy_code="ALL_COURSES",
        num_copies=1,
        explicit_barcode="BK-OS-001",
    )

    issue_dt = date.today() - timedelta(days=20)
    due_dt = date.today() - timedelta(days=5)  # 5 days overdue today
    issue_book(
        admin,
        student_identifier="STU-FINE-201",
        book_barcode="BK-OS-001",
        issue_date_val=issue_dt,
        custom_due_date=due_dt,
    )

    ret, fine_tx, _ = return_book(admin, book_barcode="BK-OS-001", return_date_val=date.today())
    assert ret.overdue_days == 5
    # MCA default fine_per_day is 3.00 -> 5 * 3.00 = 15.00
    assert ret.fine_amount == Decimal("15.00")
    assert fine_tx is not None
    assert fine_tx.status == "Unpaid"

    # Never erased automatically on return
    fines = list_fines(student_pk=stu.id)
    assert len(fines) == 1
    assert fines[0].amount == Decimal("15.00")

    # Partial payment of 5.00
    p1 = record_fine_payment(admin, fine_id=fines[0].id, amount_to_pay="5.00", payment_method="Cash")
    assert p1.fine_transaction.status == "Partial"
    assert get_fine_summary_stats()["outstanding"] == Decimal("10.00")

    # Remaining payment of 10.00
    p2 = record_fine_payment(admin, fine_id=fines[0].id, amount_to_pay="10.00", payment_method="UPI", reference_no="UPI12345")
    assert p2.fine_transaction.status == "Paid"
    assert get_fine_summary_stats()["total_collected"] == Decimal("15.00")
    assert get_fine_summary_stats()["outstanding"] == Decimal("0.00")

    rcpt_pdf = generate_payment_receipt_pdf(p2, tmp_path / "fine_receipt.pdf")
    assert rcpt_pdf.exists() and rcpt_pdf.stat().st_size > 500
