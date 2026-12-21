"""Tests for Student-Wise Reports, Course-Wise Reports, and PDF/Excel Exports (TEST 8, 9, 10)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from database.connection import session_scope
from database.models import AcademicYear, Category, Course, Membership
from services.barcode_service import export_barcode_labels_pdf, generate_student_id_card_pdf
from services.book_service import create_book_title_with_copies
from services.circulation_service import issue_book, return_book
from services.fine_service import record_fine_payment
from services.report_service import (
    export_central_report_file,
    export_student_report,
    generate_central_report,
    generate_course_wise_report,
    generate_student_wise_report,
)
from services.student_service import create_student


def test_student_course_central_reports_and_exports(isolated_env, tmp_path):
    """TEST 8, 9, 10: Verify student report totals, MCA course report, and PDF/Excel exports."""
    admin = isolated_env["admin"]
    with session_scope() as s:
        mca_id = s.scalar(select(Course.id).where(Course.code == "MCA"))
        cat_id = s.scalar(select(Category.id).limit(1))
        ay_id = s.scalar(select(AcademicYear.id).where(AcademicYear.is_current == True))
        mem_id = s.scalar(select(Membership.id).where(Membership.name == "Regular Student"))

    stu = create_student(
        admin,
        student_id="MCA-301",
        roll_number="26MCA301",
        full_name="Karthik Rao",
        course_id=mca_id,
        semester_id=None,
        academic_year_id=ay_id,
        membership_id=mem_id,
        admission_year=2026,
        email="karthik@college.edu",
        barcode_value="STU-REP-301",
    )
    create_book_title_with_copies(
        admin,
        title="Clean Architecture",
        author_name="Robert Martin",
        category_id=cat_id,
        access_policy_code="ALL_COURSES",
        num_copies=2,
    )
    # Lookup created copies
    from services.book_service import list_all_copies
    copies = list_all_copies()
    bc1, bc2 = copies[0].barcode, copies[1].barcode

    # Issue & return copy 1 (4 days overdue -> 12.00 fine, pay 7.00 -> 5.00 outstanding)
    issue_book(
        admin,
        student_identifier=stu.barcode,
        book_barcode=bc1,
        issue_date_val=date.today() - timedelta(days=15),
        custom_due_date=date.today() - timedelta(days=4),
    )
    _, fine_tx, _ = return_book(admin, book_barcode=bc1, return_date_val=date.today())
    record_fine_payment(admin, fine_id=fine_tx.id, amount_to_pay="7.00", payment_method="Cash")

    # Issue copy 2 (still active, overdue by 2 days)
    issue_book(
        admin,
        student_identifier=stu.barcode,
        book_barcode=bc2,
        issue_date_val=date.today() - timedelta(days=10),
        custom_due_date=date.today() - timedelta(days=2),
    )

    # TEST 8: Individual Student Report
    rep = generate_student_wise_report(stu.id)
    sm = rep["summary"]
    assert sm["total_books_ever_borrowed"] == 1  # same title, 2 copies
    assert sm["total_borrowing_transactions"] == 2
    assert sm["total_books_returned"] == 1
    assert sm["currently_issued_books"] == 1
    assert sm["overdue_books"] == 1
    assert sm["total_fines_generated"] == Decimal("12.00")
    assert sm["total_fines_paid"] == Decimal("7.00")
    assert sm["outstanding_fines"] == Decimal("5.00")

    # TEST 9: MCA Course-Wise Report
    c_rep = generate_course_wise_report(course_id=mca_id)
    assert len(c_rep["course_summaries"]) == 1
    mca_sum = c_rep["course_summaries"][0]
    assert mca_sum["course_code"] == "MCA"
    assert mca_sum["total_borrowed"] == 2
    assert mca_sum["returned"] == 1
    assert mca_sum["currently_issued"] == 1
    assert mca_sum["overdue"] == 1
    assert mca_sum["fine_assessed"] == Decimal("12.00")

    # TEST 10: PDF and Excel Exports + Barcode PDFs
    pdf_p = export_student_report(rep, tmp_path / "student_rep.pdf", fmt="pdf")
    xlsx_p = export_student_report(rep, tmp_path / "student_rep.xlsx", fmt="excel")
    assert pdf_p.exists() and pdf_p.stat().st_size > 1000
    assert xlsx_p.exists() and xlsx_p.stat().st_size > 1000

    cen_rep = generate_central_report("Most Borrowed Books")
    cen_pdf = export_central_report_file(cen_rep, tmp_path / "most_borrowed.pdf", fmt="pdf")
    cen_xlsx = export_central_report_file(cen_rep, tmp_path / "most_borrowed.xlsx", fmt="excel")
    assert cen_pdf.exists() and cen_xlsx.exists()

    lbl_pdf = export_barcode_labels_pdf(tmp_path / "labels.pdf", [(bc1, "Clean Architecture", "ACC-1"), (stu.barcode, stu.full_name, "MCA")])
    id_pdf = generate_student_id_card_pdf(
        tmp_path / "id_card.pdf",
        student_id=stu.student_id,
        roll_number=stu.roll_number,
        full_name=stu.full_name,
        course_name="MCA",
        semester_name="Sem 1",
        academic_year="2026-27",
        barcode_value=stu.barcode,
    )
    assert lbl_pdf.exists() and id_pdf.exists()
