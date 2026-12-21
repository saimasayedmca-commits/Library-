"""
Analytics, Dashboard live metrics, Student-Wise Reports, Course-Wise Reports,
and Central Library Reports computed directly from actual database transactions.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.orm import joinedload

from database.connection import session_scope
from database.models import (
    AcademicYear,
    AuditLog,
    Author,
    BookCopy,
    BookTitle,
    Category,
    Course,
    EBook,
    FineTransaction,
    IssueTransaction,
    Payment,
    Purchase,
    Reservation,
    ReturnTransaction,
    Semester,
    Student,
)
from services.circulation_service import sync_overdue_statuses
from services.settings_service import get_bool_setting, get_setting
from utils.excel_export import export_tabular_excel
from utils.pdf_export import export_tabular_pdf


def get_dashboard_metrics(academic_year_id: Optional[int] = None) -> Dict[str, Any]:
    """Compute all dashboard KPIs, charts, and feeds strictly from real database queries."""
    sync_overdue_statuses()
    today = date.today()

    with session_scope() as session:
        total_copies = int(session.scalar(select(func.count(BookCopy.id))) or 0)
        total_titles = int(session.scalar(select(func.count(BookTitle.id))) or 0)
        total_members = int(
            session.scalar(select(func.count(Student.id)).where(Student.membership_status == "Active")) or 0
        )

        issue_base = select(func.count(IssueTransaction.id))
        if academic_year_id:
            issue_base = issue_base.where(IssueTransaction.academic_year_id == academic_year_id)

        books_issued_active = int(
            session.scalar(issue_base.where(IssueTransaction.status.in_(["Issued", "Overdue"]))) or 0
        )
        total_issues_period = int(session.scalar(issue_base) or 0)

        ret_stmt = select(func.count(ReturnTransaction.id)).join(
            IssueTransaction, ReturnTransaction.issue_transaction_id == IssueTransaction.id
        )
        if academic_year_id:
            ret_stmt = ret_stmt.where(IssueTransaction.academic_year_id == academic_year_id)
        books_returned = int(session.scalar(ret_stmt) or 0)

        overdue_stmt = select(func.count(IssueTransaction.id)).where(
            IssueTransaction.status.in_(["Issued", "Overdue"]),
            IssueTransaction.due_date < today,
        )
        if academic_year_id:
            overdue_stmt = overdue_stmt.where(IssueTransaction.academic_year_id == academic_year_id)
        overdue_books = int(session.scalar(overdue_stmt) or 0)

        ebooks_count = int(session.scalar(select(func.count(EBook.id))) or 0)
        ebooks_accesses = int(session.scalar(select(func.coalesce(func.sum(EBook.access_count), 0))) or 0)

        # Today's summary (sidebar bottom widget)
        issued_today = int(
            session.scalar(select(func.count(IssueTransaction.id)).where(IssueTransaction.issue_date == today)) or 0
        )
        active_reservations = int(
            session.scalar(select(func.count(Reservation.id)).where(Reservation.status.in_(["Waiting", "Ready"]))) or 0
        )
        new_members_today = int(
            session.scalar(select(func.count(Student.id)).where(Student.joined_on == today)) or 0
        )
        fine_collected_today = session.scalar(
            select(func.coalesce(func.sum(Payment.amount_paid), 0)).where(func.date(Payment.paid_at) == today)
        ) or Decimal("0.00")

        # Fine Collection Summary
        total_fine_assessed = session.scalar(
            select(func.coalesce(func.sum(FineTransaction.amount), 0)).where(FineTransaction.status != "Waived")
        ) or Decimal("0.00")
        total_fine_collected = session.scalar(select(func.coalesce(func.sum(Payment.amount_paid), 0))) or Decimal("0.00")
        total_fine_unpaid = session.scalar(
            select(func.coalesce(func.sum(FineTransaction.amount - FineTransaction.paid_amount), 0)).where(
                FineTransaction.status.in_(["Unpaid", "Partial"])
            )
        ) or Decimal("0.00")

        # Circulation Overview (Last 12 months real monthly counts)
        monthly_labels: List[str] = []
        monthly_issued: List[int] = []
        monthly_returned: List[int] = []
        for offset in range(11, -1, -1):
            # Walk month by month
            y = today.year
            m = today.month - offset
            while m <= 0:
                m += 12
                y -= 1
            m_start = date(y, m, 1)
            if m == 12:
                m_end = date(y + 1, 1, 1)
            else:
                m_end = date(y, m + 1, 1)
            monthly_labels.append(m_start.strftime("%b"))

            iss_m = select(func.count(IssueTransaction.id)).where(
                IssueTransaction.issue_date >= m_start, IssueTransaction.issue_date < m_end
            )
            if academic_year_id:
                iss_m = iss_m.where(IssueTransaction.academic_year_id == academic_year_id)
            monthly_issued.append(int(session.scalar(iss_m) or 0))

            ret_m = (
                select(func.count(ReturnTransaction.id))
                .join(IssueTransaction, ReturnTransaction.issue_transaction_id == IssueTransaction.id)
                .where(ReturnTransaction.return_date >= m_start, ReturnTransaction.return_date < m_end)
            )
            if academic_year_id:
                ret_m = ret_m.where(IssueTransaction.academic_year_id == academic_year_id)
            monthly_returned.append(int(session.scalar(ret_m) or 0))

        # Books by Category (copy counts per category)
        cat_rows = session.execute(
            select(Category.name, Category.color_hex, func.count(BookCopy.id))
            .outerjoin(BookTitle, BookTitle.category_id == Category.id)
            .outerjoin(BookCopy, BookCopy.book_title_id == BookTitle.id)
            .group_by(Category.id, Category.name, Category.color_hex)
            .order_by(desc(func.count(BookCopy.id)))
        ).all()
        books_by_category = [
            {"name": r[0], "color": r[1], "count": int(r[2] or 0)} for r in cat_rows
        ]

        # Course Borrowing / Usage bars
        course_rows = session.execute(
            select(Course.code, Course.name, func.count(IssueTransaction.id))
            .outerjoin(Student, Student.course_id == Course.id)
            .outerjoin(IssueTransaction, IssueTransaction.student_id == Student.id)
            .where(Course.is_active == True)
            .group_by(Course.id, Course.code, Course.name)
            .order_by(desc(func.count(IssueTransaction.id)))
            .limit(5)
        ).all()
        course_usage = [{"code": r[0], "name": r[1], "count": int(r[2] or 0)} for r in course_rows]

        # Overdue list (top 5)
        overdue_list_rows = session.scalars(
            select(IssueTransaction)
            .options(
                joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title),
            )
            .where(IssueTransaction.status.in_(["Issued", "Overdue"]), IssueTransaction.due_date < today)
            .order_by(IssueTransaction.due_date)
            .limit(5)
        ).unique().all()
        overdue_items = [
            {
                "title": tx.book_copy.book_title.title,
                "member": tx.student.full_name,
                "course": tx.student.course.code if tx.student.course else "",
                "due_date": tx.due_date,
                "days_overdue": (today - tx.due_date).days,
            }
            for tx in overdue_list_rows
        ]

        # New Members (top 5)
        new_members_rows = session.scalars(
            select(Student)
            .options(joinedload(Student.course), joinedload(Student.semester))
            .order_by(desc(Student.created_at), desc(Student.id))
            .limit(5)
        ).unique().all()

        # Recently Issued Books (top 5)
        recent_issues = session.scalars(
            select(IssueTransaction)
            .options(
                joinedload(IssueTransaction.student),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
            )
            .order_by(desc(IssueTransaction.issue_date), desc(IssueTransaction.id))
            .limit(5)
        ).unique().all()

        # Recent Activities (top 6 audit log entries)
        recent_activities = list(
            session.scalars(select(AuditLog).order_by(desc(AuditLog.created_at)).limit(6)).all()
        )

        return {
            "total_books": total_copies,
            "total_titles": total_titles,
            "total_members": total_members,
            "books_issued": books_issued_active,
            "total_issues_period": total_issues_period,
            "books_returned": books_returned,
            "overdue_books": overdue_books,
            "ebooks_count": ebooks_count,
            "ebooks_accesses": ebooks_accesses,
            "ebooks_enabled": get_bool_setting("enable_ebooks_module", True),
            "today": {
                "issued": issued_today,
                "reservations": active_reservations,
                "new_members": new_members_today,
                "overdue": overdue_books,
                "fine_collected": Decimal(str(fine_collected_today)).quantize(Decimal("0.01")),
            },
            "fine_summary": {
                "assessed": Decimal(str(total_fine_assessed)).quantize(Decimal("0.01")),
                "collected": Decimal(str(total_fine_collected)).quantize(Decimal("0.01")),
                "unpaid": Decimal(str(total_fine_unpaid)).quantize(Decimal("0.01")),
            },
            "circulation_chart": {
                "labels": monthly_labels,
                "issued": monthly_issued,
                "returned": monthly_returned,
            },
            "books_by_category": books_by_category,
            "course_usage": course_usage,
            "overdue_items": overdue_items,
            "new_members": new_members_rows,
            "recent_issues": recent_issues,
            "recent_activities": recent_activities,
        }


def generate_student_wise_report(
    student_pk: int,
    *,
    academic_year_id: Optional[int] = None,
    semester_id: Optional[int] = None,
    course_id: Optional[int] = None,
    category_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Calculate a complete individual student report strictly from database transactions.
    Never uses cached totals.
    """
    sync_overdue_statuses()
    today = date.today()

    with session_scope() as session:
        student = session.scalar(
            select(Student)
            .options(
                joinedload(Student.course),
                joinedload(Student.semester),
                joinedload(Student.academic_year),
                joinedload(Student.membership),
            )
            .where(Student.id == student_pk)
        )
        if not student:
            raise ValueError("Student not found.")

        stmt = (
            select(IssueTransaction)
            .join(BookCopy, IssueTransaction.book_copy_id == BookCopy.id)
            .join(BookTitle, BookCopy.book_title_id == BookTitle.id)
            .options(
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.category),
                joinedload(IssueTransaction.return_record),
            )
            .where(IssueTransaction.student_id == student_pk)
            .order_by(desc(IssueTransaction.issue_date), desc(IssueTransaction.id))
        )
        if academic_year_id:
            stmt = stmt.where(IssueTransaction.academic_year_id == academic_year_id)
        if category_id:
            stmt = stmt.where(BookTitle.category_id == category_id)
        if start_date:
            stmt = stmt.where(IssueTransaction.issue_date >= start_date)
        if end_date:
            stmt = stmt.where(IssueTransaction.issue_date <= end_date)
        # Optional consistency filters if passed
        if course_id and student.course_id != course_id:
            txs = []
        elif semester_id and student.semester_id != semester_id:
            txs = []
        else:
            txs = list(session.scalars(stmt).unique().all())

        total_tx = len(txs)
        unique_titles = len({tx.book_copy.book_title_id for tx in txs})
        total_returned = sum(1 for tx in txs if tx.status == "Returned")
        currently_issued = sum(1 for tx in txs if tx.status in ("Issued", "Overdue"))
        overdue_count = sum(1 for tx in txs if tx.status in ("Issued", "Overdue") and tx.due_date < today)

        # Fines for this student (filter by date if provided)
        fine_stmt = select(FineTransaction).where(FineTransaction.student_id == student_pk)
        if start_date:
            fine_stmt = fine_stmt.where(func.date(FineTransaction.assessed_at) >= start_date)
        if end_date:
            fine_stmt = fine_stmt.where(func.date(FineTransaction.assessed_at) <= end_date)
        fines = list(session.scalars(fine_stmt).all())

        total_fines_generated = sum((f.amount for f in fines if f.status != "Waived"), Decimal("0.00"))
        total_fines_paid = sum((f.paid_amount for f in fines), Decimal("0.00"))
        outstanding_fines = sum(
            (max(Decimal("0.00"), f.amount - f.paid_amount) for f in fines if f.status in ("Unpaid", "Partial")),
            Decimal("0.00"),
        )

        return {
            "student": student,
            "summary": {
                "total_books_ever_borrowed": unique_titles,
                "total_borrowing_transactions": total_tx,
                "total_books_returned": total_returned,
                "currently_issued_books": currently_issued,
                "overdue_books": overdue_count,
                "total_fines_generated": total_fines_generated.quantize(Decimal("0.01")),
                "total_fines_paid": total_fines_paid.quantize(Decimal("0.01")),
                "outstanding_fines": outstanding_fines.quantize(Decimal("0.01")),
            },
            "transactions": txs,
            "fines": fines,
        }


def export_student_report(report_data: Dict[str, Any], output_path: str | Path, fmt: str = "pdf", academic_year_label: str = "All") -> Path:
    student: Student = report_data["student"]
    summary = report_data["summary"]
    txs: List[IssueTransaction] = report_data["transactions"]
    college_name = get_setting("college_name", "College Library")
    library_name = get_setting("library_name", "Central Library")
    curr = get_setting("currency_symbol", "₹")

    cols = ["Tx Code", "Book Title", "Author", "Barcode", "Issue Date", "Due Date", "Return Date", "Status", "Fine"]
    rows = []
    for tx in txs:
        fine_val = tx.return_record.fine_amount if tx.return_record else Decimal("0.00")
        rows.append(
            [
                tx.transaction_code,
                tx.book_copy.book_title.title,
                tx.book_copy.book_title.author.name if tx.book_copy.book_title.author else "—",
                tx.book_copy.barcode,
                tx.issue_date.strftime("%Y-%m-%d"),
                tx.due_date.strftime("%Y-%m-%d"),
                tx.return_date.strftime("%Y-%m-%d") if tx.return_date else "—",
                tx.status,
                f"{curr}{fine_val:.2f}",
            ]
        )

    summary_items = [
        ("Student Name", student.full_name),
        ("Student ID / Roll", f"{student.student_id} / {student.roll_number}"),
        ("Course / Semester", f"{student.course.code if student.course else '—'} / {student.semester.name if student.semester else '—'}"),
        ("Unique Books Borrowed", str(summary["total_books_ever_borrowed"])),
        ("Total Transactions", str(summary["total_borrowing_transactions"])),
        ("Returned / Active / Overdue", f"{summary['total_books_returned']} / {summary['currently_issued_books']} / {summary['overdue_books']}"),
        ("Total Fines / Paid", f"{curr}{summary['total_fines_generated']:.2f} / {curr}{summary['total_fines_paid']:.2f}"),
        ("Outstanding Fines", f"{curr}{summary['outstanding_fines']:.2f}"),
    ]

    if fmt.lower() == "excel":
        meta = [f"{k}: {v}" for k, v in summary_items]
        return export_tabular_excel(
            output_path,
            sheet_name="Student Report",
            college_name=college_name,
            report_title=f"Student Borrowing Report — {student.full_name} ({student.student_id})",
            columns=cols,
            rows=rows,
            metadata_lines=meta,
        )

    return export_tabular_pdf(
        output_path,
        college_name=college_name,
        library_name=library_name,
        report_title=f"Student-Wise Library Report: {student.full_name}",
        columns=cols,
        rows=rows,
        academic_year=academic_year_label,
        summary_items=summary_items,
        landscape_mode=True,
    )


def generate_course_wise_report(
    course_id: Optional[int] = None,  # None = All-Course report
    academic_year_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    """Generate course-wise or college-wide borrowing, overdue, fine, and student statistics."""
    sync_overdue_statuses()
    today = date.today()

    with session_scope() as session:
        course_stmt = select(Course).order_by(Course.code)
        if course_id:
            course_stmt = course_stmt.where(Course.id == course_id)
        courses = list(session.scalars(course_stmt).all())

        course_summaries: List[Dict[str, Any]] = []
        for c in courses:
            students_cnt = int(
                session.scalar(select(func.count(Student.id)).where(Student.course_id == c.id)) or 0
            )
            active_students = int(
                session.scalar(
                    select(func.count(Student.id)).where(Student.course_id == c.id, Student.membership_status == "Active")
                )
                or 0
            )
            tx_stmt = (
                select(IssueTransaction)
                .join(Student, IssueTransaction.student_id == Student.id)
                .where(Student.course_id == c.id)
            )
            if academic_year_id:
                tx_stmt = tx_stmt.where(IssueTransaction.academic_year_id == academic_year_id)
            if start_date:
                tx_stmt = tx_stmt.where(IssueTransaction.issue_date >= start_date)
            if end_date:
                tx_stmt = tx_stmt.where(IssueTransaction.issue_date <= end_date)
            txs = list(session.scalars(tx_stmt).all())

            total_borrowed = len(txs)
            returned = sum(1 for t in txs if t.status == "Returned")
            active = sum(1 for t in txs if t.status in ("Issued", "Overdue"))
            overdue = sum(1 for t in txs if t.status in ("Issued", "Overdue") and t.due_date < today)

            f_stmt = (
                select(FineTransaction)
                .join(Student, FineTransaction.student_id == Student.id)
                .where(Student.course_id == c.id, FineTransaction.status != "Waived")
            )
            if start_date:
                f_stmt = f_stmt.where(func.date(FineTransaction.assessed_at) >= start_date)
            if end_date:
                f_stmt = f_stmt.where(func.date(FineTransaction.assessed_at) <= end_date)
            fines = list(session.scalars(f_stmt).all())
            fine_assessed = sum((f.amount for f in fines), Decimal("0.00"))
            fine_paid = sum((f.paid_amount for f in fines), Decimal("0.00"))
            fine_unpaid = sum((max(Decimal("0.00"), f.amount - f.paid_amount) for f in fines), Decimal("0.00"))

            col_books = int(
                session.scalar(select(func.count(BookTitle.id)).where(BookTitle.course_collection_id == c.id)) or 0
            )

            course_summaries.append(
                {
                    "course_id": c.id,
                    "course_code": c.code,
                    "course_name": c.name,
                    "total_students": students_cnt,
                    "active_students": active_students,
                    "collection_titles": col_books,
                    "total_borrowed": total_borrowed,
                    "returned": returned,
                    "currently_issued": active,
                    "overdue": overdue,
                    "fine_assessed": fine_assessed.quantize(Decimal("0.01")),
                    "fine_paid": fine_paid.quantize(Decimal("0.01")),
                    "fine_unpaid": fine_unpaid.quantize(Decimal("0.01")),
                }
            )

        # Detailed transactions for selected scope
        detail_stmt = (
            select(IssueTransaction)
            .join(Student, IssueTransaction.student_id == Student.id)
            .options(
                joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
            )
            .order_by(desc(IssueTransaction.issue_date))
        )
        if course_id:
            detail_stmt = detail_stmt.where(Student.course_id == course_id)
        if academic_year_id:
            detail_stmt = detail_stmt.where(IssueTransaction.academic_year_id == academic_year_id)
        if start_date:
            detail_stmt = detail_stmt.where(IssueTransaction.issue_date >= start_date)
        if end_date:
            detail_stmt = detail_stmt.where(IssueTransaction.issue_date <= end_date)
        transactions = list(session.scalars(detail_stmt.limit(500)).unique().all())

        return {
            "course_summaries": course_summaries,
            "transactions": transactions,
        }


def generate_central_report(
    report_type: str,
    *,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    academic_year_id: Optional[int] = None,
    course_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Central Reports & Analytics engine supporting:
    - Daily Issue Report
    - Daily Return Report
    - Monthly / Annual Circulation Summary
    - Overdue Books Report
    - Fine Collection Report
    - Most Borrowed Books
    - Least Borrowed Books
    - Inventory / Copy Status Report
    - Acquisitions & Purchases Report
    """
    sync_overdue_statuses()
    today = date.today()
    sdate = start_date or (today - timedelta(days=30))
    edate = end_date or today
    curr = get_setting("currency_symbol", "₹")

    with session_scope() as session:
        if report_type == "Daily Issue Report":
            target_d = end_date or today
            txs = session.scalars(
                select(IssueTransaction)
                .options(
                    joinedload(IssueTransaction.student).joinedload(Student.course),
                    joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title),
                )
                .where(IssueTransaction.issue_date == target_d)
                .order_by(desc(IssueTransaction.id))
            ).unique().all()
            return {
                "title": f"Daily Issue Report ({target_d.strftime('%d %b %Y')})",
                "columns": ["Tx Code", "Student ID", "Student Name", "Course", "Book Title", "Barcode", "Due Date", "Status"],
                "rows": [
                    [
                        t.transaction_code,
                        t.student.student_id,
                        t.student.full_name,
                        t.student.course.code if t.student.course else "—",
                        t.book_copy.book_title.title,
                        t.book_copy.barcode,
                        t.due_date.strftime("%Y-%m-%d"),
                        t.status,
                    ]
                    for t in txs
                ],
                "totals": ["TOTAL", f"{len(txs)} issue(s)", "", "", "", "", "", ""],
            }

        if report_type == "Daily Return Report":
            target_d = end_date or today
            rets = session.scalars(
                select(ReturnTransaction)
                .options(
                    joinedload(ReturnTransaction.issue_transaction).joinedload(IssueTransaction.student).joinedload(Student.course),
                    joinedload(ReturnTransaction.issue_transaction).joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title),
                )
                .where(ReturnTransaction.return_date == target_d)
                .order_by(desc(ReturnTransaction.id))
            ).unique().all()
            total_fines = sum((r.fine_amount for r in rets), Decimal("0.00"))
            return {
                "title": f"Daily Return Report ({target_d.strftime('%d %b %Y')})",
                "columns": ["Tx Code", "Student", "Course", "Book Title", "Barcode", "Overdue Days", "Fine", "Condition"],
                "rows": [
                    [
                        r.issue_transaction.transaction_code,
                        r.issue_transaction.student.full_name,
                        r.issue_transaction.student.course.code if r.issue_transaction.student.course else "—",
                        r.issue_transaction.book_copy.book_title.title,
                        r.issue_transaction.book_copy.barcode,
                        r.overdue_days,
                        f"{curr}{r.fine_amount:.2f}",
                        r.condition_on_return,
                    ]
                    for r in rets
                ],
                "totals": ["TOTAL", f"{len(rets)} return(s)", "", "", "", "", f"{curr}{total_fines:.2f}", ""],
            }

        if report_type in ("Monthly Circulation Report", "Annual Circulation Report"):
            stmt = (
                select(IssueTransaction)
                .join(Student, IssueTransaction.student_id == Student.id)
                .options(
                    joinedload(IssueTransaction.student).joinedload(Student.course),
                    joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title),
                )
                .where(IssueTransaction.issue_date >= sdate, IssueTransaction.issue_date <= edate)
                .order_by(desc(IssueTransaction.issue_date))
            )
            if academic_year_id:
                stmt = stmt.where(IssueTransaction.academic_year_id == academic_year_id)
            if course_id:
                stmt = stmt.where(Student.course_id == course_id)
            txs = session.scalars(stmt).unique().all()
            return {
                "title": f"{report_type} ({sdate} to {edate})",
                "columns": ["Tx Code", "Student ID", "Student Name", "Course", "Book Title", "Issue Date", "Due Date", "Return Date", "Status"],
                "rows": [
                    [
                        t.transaction_code,
                        t.student.student_id,
                        t.student.full_name,
                        t.student.course.code if t.student.course else "—",
                        t.book_copy.book_title.title,
                        t.issue_date.strftime("%Y-%m-%d"),
                        t.due_date.strftime("%Y-%m-%d"),
                        t.return_date.strftime("%Y-%m-%d") if t.return_date else "—",
                        t.status,
                    ]
                    for t in txs
                ],
                "totals": ["TOTAL", f"{len(txs)} tx", "", "", "", "", "", "", ""],
            }

        if report_type == "Overdue Books Report":
            stmt = (
                select(IssueTransaction)
                .join(Student, IssueTransaction.student_id == Student.id)
                .options(
                    joinedload(IssueTransaction.student).joinedload(Student.course),
                    joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title),
                )
                .where(IssueTransaction.status.in_(["Issued", "Overdue"]), IssueTransaction.due_date < today)
                .order_by(IssueTransaction.due_date)
            )
            if course_id:
                stmt = stmt.where(Student.course_id == course_id)
            txs = session.scalars(stmt).unique().all()
            return {
                "title": "Overdue Books Report",
                "columns": ["Tx Code", "Student ID", "Student Name", "Course", "Phone", "Book Title", "Barcode", "Due Date", "Days Overdue"],
                "rows": [
                    [
                        t.transaction_code,
                        t.student.student_id,
                        t.student.full_name,
                        t.student.course.code if t.student.course else "—",
                        t.student.phone or "—",
                        t.book_copy.book_title.title,
                        t.book_copy.barcode,
                        t.due_date.strftime("%Y-%m-%d"),
                        (today - t.due_date).days,
                    ]
                    for t in txs
                ],
                "totals": ["TOTAL", f"{len(txs)} overdue", "", "", "", "", "", "", ""],
            }

        if report_type == "Fine Collection Report":
            pays = session.scalars(
                select(Payment)
                .options(joinedload(Payment.student).joinedload(Student.course), joinedload(Payment.fine_transaction))
                .where(func.date(Payment.paid_at) >= sdate, func.date(Payment.paid_at) <= edate)
                .order_by(desc(Payment.paid_at))
            ).unique().all()
            total_col = sum((p.amount_paid for p in pays), Decimal("0.00"))
            return {
                "title": f"Fine Collection Report ({sdate} to {edate})",
                "columns": ["Receipt No", "Student ID", "Student Name", "Course", "Reason", "Method", "Amount Paid", "Paid At"],
                "rows": [
                    [
                        p.receipt_number,
                        p.student.student_id,
                        p.student.full_name,
                        p.student.course.code if p.student.course else "—",
                        p.fine_transaction.reason if p.fine_transaction else "—",
                        p.payment_method,
                        f"{curr}{p.amount_paid:.2f}",
                        p.paid_at.strftime("%Y-%m-%d %H:%M"),
                    ]
                    for p in pays
                ],
                "totals": ["TOTAL", f"{len(pays)} payments", "", "", "", "", f"{curr}{total_col:.2f}", ""],
            }

        if report_type in ("Most Borrowed Books", "Least Borrowed Books"):
            order_expr = desc(func.count(IssueTransaction.id)) if report_type == "Most Borrowed Books" else func.count(IssueTransaction.id)
            rows_raw = session.execute(
                select(
                    BookTitle.title,
                    Author.name,
                    Category.name,
                    func.count(func.distinct(BookCopy.id)),
                    func.count(IssueTransaction.id),
                )
                .join(Author, BookTitle.author_id == Author.id)
                .join(Category, BookTitle.category_id == Category.id)
                .outerjoin(BookCopy, BookCopy.book_title_id == BookTitle.id)
                .outerjoin(IssueTransaction, IssueTransaction.book_copy_id == BookCopy.id)
                .group_by(BookTitle.id, BookTitle.title, Author.name, Category.name)
                .order_by(order_expr, BookTitle.title)
                .limit(100)
            ).all()
            return {
                "title": report_type,
                "columns": ["Book Title", "Author", "Category", "Total Copies", "Total Times Borrowed"],
                "rows": [[r[0], r[1], r[2], int(r[3] or 0), int(r[4] or 0)] for r in rows_raw],
                "totals": ["TOTAL", f"{len(rows_raw)} titles", "", "", str(sum(int(r[4] or 0) for r in rows_raw))],
            }

        if report_type == "Inventory Report":
            copies = session.scalars(
                select(BookCopy)
                .options(
                    joinedload(BookCopy.book_title).joinedload(BookTitle.author),
                    joinedload(BookCopy.book_title).joinedload(BookTitle.category),
                )
                .order_by(BookCopy.accession_number)
            ).unique().all()
            total_val = sum((c.price for c in copies), Decimal("0.00"))
            return {
                "title": "Library Physical Inventory Report",
                "columns": ["Accession No", "Barcode", "Title", "Author", "Category", "Shelf/Rack", "Condition", "Status", "Price"],
                "rows": [
                    [
                        c.accession_number,
                        c.barcode,
                        c.book_title.title,
                        c.book_title.author.name if c.book_title.author else "—",
                        c.book_title.category.name if c.book_title.category else "—",
                        f"{c.shelf_number or '-'}/{c.rack_number or '-'}",
                        c.book_condition,
                        c.status,
                        f"{curr}{c.price:.2f}",
                    ]
                    for c in copies
                ],
                "totals": ["TOTAL", f"{len(copies)} copies", "", "", "", "", "", "", f"{curr}{total_val:.2f}"],
            }

        # Acquisitions Report
        purchases = session.scalars(
            select(Purchase)
            .options(joinedload(Purchase.supplier))
            .where(Purchase.purchase_date >= sdate, Purchase.purchase_date <= edate)
            .order_by(desc(Purchase.purchase_date))
        ).unique().all()
        total_exp = sum((p.total_amount for p in purchases), Decimal("0.00"))
        return {
            "title": f"Acquisitions & Expenditure Report ({sdate} to {edate})",
            "columns": ["Invoice No", "Supplier", "Purchase Date", "Total Amount", "Notes"],
            "rows": [
                [
                    p.invoice_number,
                    p.supplier.name if p.supplier else "—",
                    p.purchase_date.strftime("%Y-%m-%d"),
                    f"{curr}{p.total_amount:.2f}",
                    p.notes or "",
                ]
                for p in purchases
            ],
            "totals": ["TOTAL", f"{len(purchases)} invoices", "", f"{curr}{total_exp:.2f}", ""],
        }


def export_central_report_file(report_data: Dict[str, Any], output_path: str | Path, fmt: str = "pdf", academic_year: str = "All", date_range_label: str = "") -> Path:
    college_name = get_setting("college_name", "College Library")
    library_name = get_setting("library_name", "Central Library")
    if fmt.lower() == "excel":
        return export_tabular_excel(
            output_path,
            sheet_name="Report",
            college_name=college_name,
            report_title=report_data["title"],
            columns=report_data["columns"],
            rows=report_data["rows"],
            totals_row=report_data.get("totals"),
        )
    return export_tabular_pdf(
        output_path,
        college_name=college_name,
        library_name=library_name,
        report_title=report_data["title"],
        columns=report_data["columns"],
        rows=report_data["rows"],
        academic_year=academic_year,
        date_range_label=date_range_label or "Selected Range",
        totals_row=report_data.get("totals"),
        landscape_mode=len(report_data["columns"]) >= 7,
    )
