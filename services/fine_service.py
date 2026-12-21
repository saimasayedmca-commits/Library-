"""
Fine management, partial/full payment transactions, receipts, and reporting service.
Never erases outstanding fines automatically on return.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import joinedload

from database.connection import session_scope
from database.models import BookCopy, FineTransaction, IssueTransaction, Payment, Student
from services.auth_service import log_audit
from services.settings_service import get_bool_setting, get_setting
from utils.excel_export import export_tabular_excel
from utils.helpers import generate_code
from utils.pdf_export import export_receipt_pdf, export_tabular_pdf
from utils.security import UserSession
from utils.validators import parse_decimal


def list_fines(status_filter: Optional[str] = None, query: str = "", student_pk: Optional[int] = None) -> List[FineTransaction]:
    with session_scope() as session:
        stmt = (
            select(FineTransaction)
            .join(Student, FineTransaction.student_id == Student.id)
            .options(
                joinedload(FineTransaction.student).joinedload(Student.course),
                joinedload(FineTransaction.issue_transaction)
                .joinedload(IssueTransaction.book_copy)
                .joinedload(BookCopy.book_title),
                joinedload(FineTransaction.payments),
            )
            .order_by(desc(FineTransaction.assessed_at))
        )
        if status_filter and status_filter != "All":
            stmt = stmt.where(FineTransaction.status == status_filter)
        if student_pk:
            stmt = stmt.where(FineTransaction.student_id == student_pk)
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    Student.full_name.ilike(like),
                    Student.student_id.ilike(like),
                    Student.barcode.ilike(like),
                    FineTransaction.reason.ilike(like),
                )
            )
        return list(session.scalars(stmt).unique().all())


def create_manual_fine(
    actor: Optional[UserSession],
    *,
    student_pk: int,
    reason: str,
    amount: Decimal | str,
    notes: str = "",
) -> FineTransaction:
    amt = parse_decimal(amount, "Fine Amount", allow_zero=False)
    with session_scope() as session:
        student = session.get(Student, student_pk)
        if not student:
            raise ValueError("Student not found.")
        ft = FineTransaction(
            student_id=student_pk,
            reason=reason or "Manual",
            amount=amt,
            paid_amount=Decimal("0.00"),
            status="Unpaid",
            assessed_by_user_id=actor.user_id if actor else None,
            notes=notes.strip() or None,
        )
        session.add(ft)
        session.flush()
        log_audit(session, actor, "FINE_ASSESSED", "FineTransaction", ft.id, {"student_id": student.student_id, "amount": str(amt)})
        return ft


def record_fine_payment(
    actor: Optional[UserSession],
    *,
    fine_id: int,
    amount_to_pay: Decimal | str,
    payment_method: str = "Cash",
    reference_no: str = "",
    notes: str = "",
) -> Payment:
    pay_amt = parse_decimal(amount_to_pay, "Payment Amount", allow_zero=False)
    allow_partial = get_bool_setting("allow_partial_fine_payment", True)

    with session_scope() as session:
        fine = session.scalar(
            select(FineTransaction)
            .options(joinedload(FineTransaction.student).joinedload(Student.course))
            .where(FineTransaction.id == fine_id)
            .with_for_update()
        )
        if not fine:
            raise ValueError("Fine record not found.")
        if fine.status in ("Paid", "Waived"):
            raise ValueError(f"This fine is already marked '{fine.status}'.")

        remaining = (fine.amount - fine.paid_amount).quantize(Decimal("0.01"))
        if pay_amt > remaining:
            raise ValueError(f"Payment ({pay_amt}) exceeds remaining balance ({remaining}).")
        if not allow_partial and pay_amt < remaining:
            raise ValueError(f"Partial payments are disabled in Settings. Full balance ({remaining}) is required.")

        fine.paid_amount = (fine.paid_amount + pay_amt).quantize(Decimal("0.01"))
        fine.status = "Paid" if fine.paid_amount >= fine.amount else "Partial"

        receipt_no = generate_code("PAY")
        payment = Payment(
            receipt_number=receipt_no,
            fine_transaction_id=fine.id,
            student_id=fine.student_id,
            amount_paid=pay_amt,
            payment_method=payment_method or "Cash",
            reference_no=reference_no.strip() or None,
            collected_by_user_id=actor.user_id if actor else None,
            notes=notes.strip() or None,
        )
        session.add(payment)
        session.flush()
        log_audit(
            session,
            actor,
            "FINE_PAYMENT_RECORDED",
            "Payment",
            payment.id,
            {"receipt_number": receipt_no, "amount": str(pay_amt), "fine_id": fine.id},
        )
        return session.scalar(
            select(Payment)
            .options(
                joinedload(Payment.student).joinedload(Student.course),
                joinedload(Payment.fine_transaction),
            )
            .where(Payment.id == payment.id)
        )


def waive_fine(actor: UserSession, fine_id: int, notes: str = "") -> None:
    if not actor.has_permission("waive_fines"):
        raise PermissionError("Administrator permission is required to waive fines.")
    with session_scope() as session:
        fine = session.get(FineTransaction, fine_id)
        if not fine:
            raise ValueError("Fine record not found.")
        if fine.status == "Paid":
            raise ValueError("Cannot waive a fine that has already been paid.")
        fine.status = "Waived"
        fine.notes = (fine.notes + " | " if fine.notes else "") + f"Waived by {actor.username}: {notes}".strip()
        log_audit(session, actor, "FINE_WAIVED", "FineTransaction", fine.id, {"reason": notes})


def get_fine_summary_stats() -> Dict[str, Decimal]:
    with session_scope() as session:
        total_assessed = session.scalar(
            select(func.coalesce(func.sum(FineTransaction.amount), 0)).where(FineTransaction.status != "Waived")
        ) or Decimal("0.00")
        total_collected = session.scalar(select(func.coalesce(func.sum(Payment.amount_paid), 0))) or Decimal("0.00")
        unpaid_balance = session.scalar(
            select(func.coalesce(func.sum(FineTransaction.amount - FineTransaction.paid_amount), 0)).where(
                FineTransaction.status.in_(["Unpaid", "Partial"])
            )
        ) or Decimal("0.00")
        return {
            "total_assessed": Decimal(str(total_assessed)).quantize(Decimal("0.01")),
            "total_collected": Decimal(str(total_collected)).quantize(Decimal("0.01")),
            "outstanding": Decimal(str(unpaid_balance)).quantize(Decimal("0.01")),
        }


def list_payments(limit: int = 200) -> List[Payment]:
    with session_scope() as session:
        return list(
            session.scalars(
                select(Payment)
                .options(joinedload(Payment.student).joinedload(Student.course), joinedload(Payment.fine_transaction))
                .order_by(desc(Payment.paid_at))
                .limit(limit)
            )
            .unique()
            .all()
        )


def generate_payment_receipt_pdf(payment: Payment, output_path: str | Path) -> Path:
    college_name = get_setting("college_name", "College Library")
    library_name = get_setting("library_name", "Central Library")
    curr = get_setting("currency_symbol", "₹")
    fine = payment.fine_transaction
    remaining = max(Decimal("0.00"), fine.amount - fine.paid_amount)
    fields = [
        ("Receipt Number", payment.receipt_number),
        ("Student Name", payment.student.full_name),
        ("Student ID", payment.student.student_id),
        ("Course", payment.student.course.code if payment.student.course else "—"),
        ("Fine Reason", fine.reason),
        ("Total Fine Assessed", f"{curr}{fine.amount:.2f}"),
        ("Amount Paid Now", f"{curr}{payment.amount_paid:.2f}"),
        ("Remaining Balance", f"{curr}{remaining:.2f}"),
        ("Payment Method", payment.payment_method),
        ("Reference No", payment.reference_no or "—"),
        ("Paid At", payment.paid_at.strftime("%d %b %Y, %I:%M %p")),
    ]
    return export_receipt_pdf(
        output_path,
        college_name=college_name,
        library_name=library_name,
        receipt_title="FINE PAYMENT RECEIPT",
        receipt_number=payment.receipt_number,
        fields=fields,
    )


def export_fines_report(output_path: str | Path, fines: List[FineTransaction], fmt: str = "pdf") -> Path:
    college_name = get_setting("college_name", "College Library")
    library_name = get_setting("library_name", "Central Library")
    curr = get_setting("currency_symbol", "₹")
    cols = ["Student ID", "Student Name", "Course", "Reason", "Assessed", "Paid", "Balance", "Status", "Date"]
    total_amt = sum((f.amount for f in fines), Decimal("0.00"))
    total_paid = sum((f.paid_amount for f in fines), Decimal("0.00"))
    total_bal = sum((max(Decimal("0.00"), f.amount - f.paid_amount) for f in fines if f.status != "Waived"), Decimal("0.00"))
    rows = [
        [
            f.student.student_id,
            f.student.full_name,
            f.student.course.code if f.student.course else "—",
            f.reason,
            f"{curr}{f.amount:.2f}",
            f"{curr}{f.paid_amount:.2f}",
            f"{curr}{max(Decimal('0.00'), f.amount - f.paid_amount):.2f}",
            f.status,
            f.assessed_at.strftime("%Y-%m-%d"),
        ]
        for f in fines
    ]
    totals = ["TOTAL", "", "", "", f"{curr}{total_amt:.2f}", f"{curr}{total_paid:.2f}", f"{curr}{total_bal:.2f}", "", ""]
    if fmt.lower() == "excel":
        return export_tabular_excel(
            output_path,
            sheet_name="Fine Report",
            college_name=college_name,
            report_title="Library Fine Collection & Outstanding Report",
            columns=cols,
            rows=rows,
            totals_row=totals,
        )
    return export_tabular_pdf(
        output_path,
        college_name=college_name,
        library_name=library_name,
        report_title="Library Fine Collection & Outstanding Report",
        columns=cols,
        rows=rows,
        totals_row=totals,
        landscape_mode=True,
    )
