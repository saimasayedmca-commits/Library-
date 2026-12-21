"""
Core Circulation service: Book Issue, Book Return, Renewal, History, and Overdue tracking.
All critical state changes execute inside atomic database transactions.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import joinedload

from database.connection import session_scope
from database.models import (
    AcademicYear,
    BookCopy,
    BookTitle,
    Course,
    FineTransaction,
    IssueTransaction,
    Notification,
    Renewal,
    Reservation,
    ReturnTransaction,
    Student,
)
from services.auth_service import log_audit
from services.settings_service import get_decimal_setting, get_int_setting, get_setting
from utils.helpers import generate_code
from utils.pdf_export import export_receipt_pdf
from utils.security import UserSession


def _get_effective_borrowing_rules(student: Student) -> Tuple[int, int, int, Decimal]:
    """Return (max_books, loan_days, max_renewals, effective_fine_per_day) for a student."""
    course = student.course
    membership = student.membership

    max_books = (
        membership.max_books_override
        if membership and membership.max_books_override is not None
        else course.max_books_allowed
    )
    loan_days = (
        membership.loan_period_override
        if membership and membership.loan_period_override is not None
        else course.loan_period_days
    )
    max_renewals = course.max_renewals
    base_fine = course.fine_per_day if course.fine_per_day is not None else get_decimal_setting("default_fine_per_day", "2.00")
    mult = membership.fine_multiplier if membership and membership.fine_multiplier is not None else Decimal("1.00")
    effective_fine = (base_fine * mult).quantize(Decimal("0.01"))
    return max_books, loan_days, max_renewals, effective_fine


def check_access_policy(student: Student, book_title: BookTitle) -> Tuple[bool, str]:
    """
    Evaluate whether `student` is allowed to borrow `book_title` based on `access_policy_code`.
    Course of student and course collection of book are strictly separate concepts.
    """
    policy = book_title.access_policy_code
    if policy == "REFERENCE_ONLY":
        return False, "This book is marked 'Reference Only' and cannot be issued for outside borrowing."
    if policy == "ALL_COURSES":
        return True, "Allowed (All Courses policy)."
    if policy == "OWN_COURSE_ONLY":
        if book_title.course_collection_id is None:
            return True, "Allowed (General collection)."
        if student.course_id == book_title.course_collection_id:
            return True, "Allowed (Matches student's course)."
        col_code = book_title.course_collection.code if book_title.course_collection else "assigned course"
        return (
            False,
            f"Access denied: '{book_title.title}' is restricted to {col_code} students only (Own Course Only policy).",
        )
    if policy == "SELECTED_COURSES":
        allowed_ids = {c.id for c in (book_title.allowed_courses or [])}
        if student.course_id in allowed_ids:
            return True, "Allowed (Student's course is in Selected Courses)."
        allowed_codes = ", ".join(sorted(c.code for c in (book_title.allowed_courses or []))) or "None"
        return (
            False,
            f"Access denied: '{book_title.title}' is restricted to selected courses ({allowed_codes}). "
            f"Student belongs to {student.course.code}.",
        )
    return False, f"Unknown access policy '{policy}'."


def get_student_active_issues(student_pk: int) -> List[IssueTransaction]:
    with session_scope() as session:
        return list(
            session.scalars(
                select(IssueTransaction)
                .options(
                    joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
                )
                .where(
                    IssueTransaction.student_id == student_pk,
                    IssueTransaction.status.in_(["Issued", "Overdue"]),
                )
                .order_by(IssueTransaction.due_date)
            )
            .unique()
            .all()
        )


def issue_book(
    actor: Optional[UserSession],
    *,
    student_identifier: str,
    book_barcode: str,
    issue_date_val: Optional[date] = None,
    custom_due_date: Optional[date] = None,
    notes: Optional[str] = None,
) -> IssueTransaction:
    """
    Issue a physical book copy to a student inside a single ACID transaction.
    `student_identifier` may match student barcode, student_id, or roll_number.
    `book_barcode` may match physical copy barcode or accession_number.
    """
    s_ident = (student_identifier or "").strip()
    b_ident = (book_barcode or "").strip()
    if not s_ident:
        raise ValueError("Student barcode or Student ID is required.")
    if not b_ident:
        raise ValueError("Book copy barcode or Accession Number is required.")

    today = issue_date_val or date.today()

    with session_scope() as session:
        student = session.scalar(
            select(Student)
            .options(
                joinedload(Student.course),
                joinedload(Student.semester),
                joinedload(Student.membership),
            )
            .where(
                or_(
                    Student.barcode == s_ident,
                    Student.student_id == s_ident,
                    Student.roll_number == s_ident,
                )
            )
        )
        if not student:
            raise ValueError(f"Student not found for '{s_ident}'.")
        if student.membership_status != "Active":
            raise ValueError(
                f"Cannot issue books: {student.full_name}'s membership status is '{student.membership_status}'."
            )
        if student.course and not student.course.is_active:
            raise ValueError(f"Cannot issue books: Course '{student.course.code}' is inactive.")

        copy = session.scalar(
            select(BookCopy)
            .options(
                joinedload(BookCopy.book_title).joinedload(BookTitle.course_collection),
                joinedload(BookCopy.book_title).joinedload(BookTitle.allowed_courses),
                joinedload(BookCopy.book_title).joinedload(BookTitle.author),
            )
            .where(or_(BookCopy.barcode == b_ident, BookCopy.accession_number == b_ident))
            .with_for_update()
        )
        if not copy:
            raise ValueError(f"Book barcode not registered: '{b_ident}'.")

        # Prevent duplicate active issue for same physical copy
        existing_active = session.scalar(
            select(IssueTransaction).where(
                IssueTransaction.book_copy_id == copy.id,
                IssueTransaction.status.in_(["Issued", "Overdue"]),
            )
        )
        if existing_active:
            raise ValueError(
                f"Book copy '{copy.barcode}' is already issued (Transaction {existing_active.transaction_code})."
            )

        if copy.status == "Reserved":
            # Allow only if THIS student holds the Ready reservation for this copy/title
            ready_res = session.scalar(
                select(Reservation).where(
                    Reservation.book_title_id == copy.book_title_id,
                    Reservation.student_id == student.id,
                    Reservation.status == "Ready",
                )
            )
            if not ready_res:
                raise ValueError(f"Copy '{copy.barcode}' is currently reserved for another member.")
        elif copy.status != "Available":
            raise ValueError(f"Copy '{copy.barcode}' is not available for issue (current status: {copy.status}).")

        # Check access policy
        allowed, reason = check_access_policy(student, copy.book_title)
        if not allowed:
            raise ValueError(reason)

        # Check borrowing limit
        max_books, loan_days, _, _ = _get_effective_borrowing_rules(student)
        active_count = session.scalar(
            select(func.count(IssueTransaction.id)).where(
                IssueTransaction.student_id == student.id,
                IssueTransaction.status.in_(["Issued", "Overdue"]),
            )
        ) or 0
        if active_count >= max_books:
            raise ValueError(
                f"Borrowing limit reached: {student.full_name} already has {active_count}/{max_books} active books."
            )

        due_dt = custom_due_date or (today + timedelta(days=loan_days))
        if due_dt < today:
            raise ValueError("Due date cannot be earlier than the issue date.")

        current_ay = session.scalar(select(AcademicYear).where(AcademicYear.is_current == True))
        tx_code = generate_code("ISS")
        tx = IssueTransaction(
            transaction_code=tx_code,
            student_id=student.id,
            book_copy_id=copy.id,
            academic_year_id=student.academic_year_id or (current_ay.id if current_ay else None),
            issued_by_user_id=actor.user_id if actor else None,
            issue_date=today,
            due_date=due_dt,
            status="Issued",
            renewal_count=0,
            notes=(notes or "").strip() or None,
        )
        copy.status = "Issued"
        session.add(tx)

        # Fulfill matching reservation if present
        matching_res = session.scalar(
            select(Reservation).where(
                Reservation.book_title_id == copy.book_title_id,
                Reservation.student_id == student.id,
                Reservation.status.in_(["Ready", "Waiting"]),
            )
        )
        if matching_res:
            matching_res.status = "Fulfilled"
            matching_res.book_copy_id = copy.id

        session.flush()
        log_audit(
            session,
            actor,
            "BOOK_ISSUED",
            "IssueTransaction",
            tx.id,
            {
                "transaction_code": tx_code,
                "student_id": student.student_id,
                "copy_barcode": copy.barcode,
                "due_date": due_dt.isoformat(),
            },
        )
        return _load_issue_tx(session, tx.id)


def _load_issue_tx(session, tx_id: int) -> IssueTransaction:
    return session.scalar(
        select(IssueTransaction)
        .options(
            joinedload(IssueTransaction.student).joinedload(Student.course),
            joinedload(IssueTransaction.student).joinedload(Student.semester),
            joinedload(IssueTransaction.student).joinedload(Student.membership),
            joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
            joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.course_collection),
            joinedload(IssueTransaction.academic_year),
            joinedload(IssueTransaction.return_record),
        )
        .where(IssueTransaction.id == tx_id)
    )


def preview_return_by_barcode(book_barcode: str, return_date_val: Optional[date] = None) -> Dict[str, Any]:
    """
    Look up an active issue transaction by scanned book barcode and compute overdue days & applicable fine
    without committing yet, so the librarian can review before confirming return.
    """
    b_ident = (book_barcode or "").strip()
    if not b_ident:
        raise ValueError("Scan or enter a book barcode.")
    rdate = return_date_val or date.today()

    with session_scope() as session:
        copy = session.scalar(
            select(BookCopy)
            .options(joinedload(BookCopy.book_title).joinedload(BookTitle.author))
            .where(or_(BookCopy.barcode == b_ident, BookCopy.accession_number == b_ident))
        )
        if not copy:
            raise ValueError(f"Book barcode not registered: '{b_ident}'.")

        tx = session.scalar(
            select(IssueTransaction)
            .options(
                joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(IssueTransaction.student).joinedload(Student.semester),
                joinedload(IssueTransaction.student).joinedload(Student.membership),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
            )
            .where(
                IssueTransaction.book_copy_id == copy.id,
                IssueTransaction.status.in_(["Issued", "Overdue"]),
            )
        )
        if not tx:
            raise ValueError(f"Book copy '{copy.barcode}' ({copy.book_title.title}) has no active issue transaction.")

        overdue_days = max(0, (rdate - tx.due_date).days)
        _, _, _, fine_rate = _get_effective_borrowing_rules(tx.student)
        fine_amount = (Decimal(overdue_days) * fine_rate).quantize(Decimal("0.01"))
        return {
            "issue_tx": tx,
            "copy": copy,
            "student": tx.student,
            "overdue_days": overdue_days,
            "fine_per_day": fine_rate,
            "fine_amount": fine_amount,
            "return_date": rdate,
        }


def return_book(
    actor: Optional[UserSession],
    *,
    book_barcode: str,
    return_date_val: Optional[date] = None,
    condition_on_return: str = "Good",
    notes: Optional[str] = None,
) -> Tuple[ReturnTransaction, Optional[FineTransaction], Optional[Reservation]]:
    """
    Record book return inside an atomic transaction.
    Creates a FineTransaction if overdue (never auto-waived/erased).
    If a Waiting reservation exists for the title, promotes the earliest one to Ready.
    """
    b_ident = (book_barcode or "").strip()
    if not b_ident:
        raise ValueError("Book barcode is required.")
    rdate = return_date_val or date.today()

    with session_scope() as session:
        copy = session.scalar(
            select(BookCopy)
            .options(joinedload(BookCopy.book_title))
            .where(or_(BookCopy.barcode == b_ident, BookCopy.accession_number == b_ident))
            .with_for_update()
        )
        if not copy:
            raise ValueError(f"Book barcode not registered: '{b_ident}'.")

        tx = session.scalar(
            select(IssueTransaction)
            .options(
                joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(IssueTransaction.student).joinedload(Student.membership),
            )
            .where(
                IssueTransaction.book_copy_id == copy.id,
                IssueTransaction.status.in_(["Issued", "Overdue"]),
            )
            .with_for_update()
        )
        if not tx:
            raise ValueError(f"No active issue transaction found for copy '{copy.barcode}'.")

        overdue_days = max(0, (rdate - tx.due_date).days)
        _, _, _, fine_rate = _get_effective_borrowing_rules(tx.student)
        fine_amount = (Decimal(overdue_days) * fine_rate).quantize(Decimal("0.01"))

        tx.return_date = rdate
        tx.status = "Returned"

        ret = ReturnTransaction(
            issue_transaction_id=tx.id,
            returned_by_user_id=actor.user_id if actor else None,
            return_date=rdate,
            overdue_days=overdue_days,
            fine_amount=fine_amount,
            condition_on_return=condition_on_return or "Good",
            notes=(notes or "").strip() or None,
        )
        session.add(ret)

        fine_tx: Optional[FineTransaction] = None
        if fine_amount > Decimal("0.00"):
            fine_tx = FineTransaction(
                student_id=tx.student_id,
                issue_transaction_id=tx.id,
                reason="Overdue",
                amount=fine_amount,
                paid_amount=Decimal("0.00"),
                status="Unpaid",
                assessed_by_user_id=actor.user_id if actor else None,
                notes=f"{overdue_days} day(s) overdue @ {fine_rate}/day",
            )
            session.add(fine_tx)

        # Update copy condition & availability (or hold for next Waiting reservation)
        copy.book_condition = condition_on_return or copy.book_condition
        promoted_res: Optional[Reservation] = None
        if condition_on_return in ("Damaged", "Lost"):
            copy.status = condition_on_return
        else:
            next_res = session.scalar(
                select(Reservation)
                .options(joinedload(Reservation.student))
                .where(
                    Reservation.book_title_id == copy.book_title_id,
                    Reservation.status == "Waiting",
                )
                .order_by(Reservation.priority_order, Reservation.reserved_at)
            )
            if next_res:
                hold_hours = get_int_setting("reservation_expiry_hours", 48)
                next_res.status = "Ready"
                next_res.book_copy_id = copy.id
                next_res.notified_at = datetime.now(timezone.utc)
                next_res.expires_at = datetime.now(timezone.utc) + timedelta(hours=hold_hours)
                copy.status = "Reserved"
                promoted_res = next_res
                session.add(
                    Notification(
                        notif_type="ReservationReady",
                        title="Reserved Book Available",
                        message=f"'{copy.book_title.title}' ({copy.barcode}) is ready for {next_res.student.full_name} ({next_res.student.student_id}).",
                        severity="info",
                        entity_type="Reservation",
                        entity_id=str(next_res.id),
                    )
                )
            else:
                copy.status = "Available"

        session.flush()
        log_audit(
            session,
            actor,
            "BOOK_RETURNED",
            "ReturnTransaction",
            ret.id,
            {
                "transaction_code": tx.transaction_code,
                "copy_barcode": copy.barcode,
                "overdue_days": overdue_days,
                "fine_amount": str(fine_amount),
            },
        )
        return ret, fine_tx, promoted_res


def renew_book(
    actor: Optional[UserSession],
    *,
    issue_transaction_id: int,
    extra_days: Optional[int] = None,
    notes: Optional[str] = None,
) -> IssueTransaction:
    with session_scope() as session:
        tx = session.scalar(
            select(IssueTransaction)
            .options(
                joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(IssueTransaction.student).joinedload(Student.membership),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title),
            )
            .where(IssueTransaction.id == issue_transaction_id)
            .with_for_update()
        )
        if not tx:
            raise ValueError("Issue transaction not found.")
        if tx.status not in ("Issued", "Overdue"):
            raise ValueError("Only active issued books can be renewed.")

        # Block renewal if another member is waiting for this title
        waiting = session.scalar(
            select(Reservation).where(
                Reservation.book_title_id == tx.book_copy.book_title_id,
                Reservation.status == "Waiting",
                Reservation.student_id != tx.student_id,
            )
        )
        if waiting:
            raise ValueError("Cannot renew: another member has an active reservation waiting for this title.")

        _, loan_days, max_renewals, _ = _get_effective_borrowing_rules(tx.student)
        if tx.renewal_count >= max_renewals:
            raise ValueError(f"Renewal limit reached ({tx.renewal_count}/{max_renewals} renewals used).")

        days_to_add = extra_days if (extra_days and extra_days > 0) else loan_days
        base_date = max(date.today(), tx.due_date)
        prev_due = tx.due_date
        new_due = base_date + timedelta(days=days_to_add)

        tx.due_date = new_due
        tx.renewal_count += 1
        tx.status = "Issued"
        session.add(
            Renewal(
                issue_transaction_id=tx.id,
                renewed_by_user_id=actor.user_id if actor else None,
                previous_due_date=prev_due,
                new_due_date=new_due,
                notes=(notes or "").strip() or None,
            )
        )
        session.flush()
        log_audit(
            session,
            actor,
            "BOOK_RENEWED",
            "IssueTransaction",
            tx.id,
            {"transaction_code": tx.transaction_code, "new_due_date": new_due.isoformat()},
        )
        return _load_issue_tx(session, tx.id)


def sync_overdue_statuses() -> int:
    """Mark any active 'Issued' transactions past due_date as 'Overdue' and return count."""
    today = date.today()
    with session_scope() as session:
        rows = session.scalars(
            select(IssueTransaction).where(
                IssueTransaction.status == "Issued",
                IssueTransaction.due_date < today,
            )
        ).all()
        for tx in rows:
            tx.status = "Overdue"
        return len(rows)


def list_issue_history(
    query: str = "",
    status_filter: Optional[str] = None,
    course_id: Optional[int] = None,
    academic_year_id: Optional[int] = None,
    limit: int = 300,
) -> List[IssueTransaction]:
    sync_overdue_statuses()
    with session_scope() as session:
        stmt = (
            select(IssueTransaction)
            .join(Student, IssueTransaction.student_id == Student.id)
            .join(BookCopy, IssueTransaction.book_copy_id == BookCopy.id)
            .join(BookTitle, BookCopy.book_title_id == BookTitle.id)
            .options(
                joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
                joinedload(IssueTransaction.academic_year),
            )
            .order_by(desc(IssueTransaction.issue_date), desc(IssueTransaction.id))
        )
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    IssueTransaction.transaction_code.ilike(like),
                    Student.full_name.ilike(like),
                    Student.student_id.ilike(like),
                    Student.barcode.ilike(like),
                    BookCopy.barcode.ilike(like),
                    BookCopy.accession_number.ilike(like),
                    BookTitle.title.ilike(like),
                )
            )
        if status_filter and status_filter != "All":
            stmt = stmt.where(IssueTransaction.status == status_filter)
        if course_id:
            stmt = stmt.where(Student.course_id == course_id)
        if academic_year_id:
            stmt = stmt.where(IssueTransaction.academic_year_id == academic_year_id)
        return list(session.scalars(stmt.limit(limit)).unique().all())


def list_return_history(query: str = "", limit: int = 300) -> List[ReturnTransaction]:
    with session_scope() as session:
        stmt = (
            select(ReturnTransaction)
            .join(IssueTransaction, ReturnTransaction.issue_transaction_id == IssueTransaction.id)
            .join(Student, IssueTransaction.student_id == Student.id)
            .join(BookCopy, IssueTransaction.book_copy_id == BookCopy.id)
            .join(BookTitle, BookCopy.book_title_id == BookTitle.id)
            .options(
                joinedload(ReturnTransaction.issue_transaction).joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(ReturnTransaction.issue_transaction).joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title),
            )
            .order_by(desc(ReturnTransaction.return_date), desc(ReturnTransaction.id))
        )
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    IssueTransaction.transaction_code.ilike(like),
                    Student.full_name.ilike(like),
                    Student.student_id.ilike(like),
                    BookCopy.barcode.ilike(like),
                    BookTitle.title.ilike(like),
                )
            )
        return list(session.scalars(stmt.limit(limit)).unique().all())


def list_overdue_books(course_id: Optional[int] = None, limit: int = 300) -> List[Dict[str, Any]]:
    sync_overdue_statuses()
    today = date.today()
    with session_scope() as session:
        stmt = (
            select(IssueTransaction)
            .join(Student, IssueTransaction.student_id == Student.id)
            .options(
                joinedload(IssueTransaction.student).joinedload(Student.course),
                joinedload(IssueTransaction.student).joinedload(Student.membership),
                joinedload(IssueTransaction.book_copy).joinedload(BookCopy.book_title).joinedload(BookTitle.author),
            )
            .where(IssueTransaction.status.in_(["Issued", "Overdue"]), IssueTransaction.due_date < today)
            .order_by(IssueTransaction.due_date)
        )
        if course_id:
            stmt = stmt.where(Student.course_id == course_id)
        rows = session.scalars(stmt.limit(limit)).unique().all()
        out: List[Dict[str, Any]] = []
        for tx in rows:
            days = (today - tx.due_date).days
            _, _, _, rate = _get_effective_borrowing_rules(tx.student)
            est_fine = (Decimal(days) * rate).quantize(Decimal("0.01"))
            out.append(
                {
                    "issue_tx": tx,
                    "days_overdue": days,
                    "estimated_fine": est_fine,
                }
            )
        return out


def generate_issue_receipt_pdf(tx: IssueTransaction, output_path: str | Path) -> Path:
    college_name = get_setting("college_name", "College Library")
    library_name = get_setting("library_name", "Central Library")
    fields = [
        ("Transaction Code", tx.transaction_code),
        ("Student Name", tx.student.full_name),
        ("Student ID / Roll No", f"{tx.student.student_id} / {tx.student.roll_number}"),
        ("Course", tx.student.course.code if tx.student.course else "—"),
        ("Book Title", tx.book_copy.book_title.title),
        ("Author", tx.book_copy.book_title.author.name if tx.book_copy.book_title.author else "—"),
        ("Accession No / Barcode", f"{tx.book_copy.accession_number} / {tx.book_copy.barcode}"),
        ("Issue Date", tx.issue_date.strftime("%d %b %Y")),
        ("Due Date", tx.due_date.strftime("%d %b %Y")),
    ]
    return export_receipt_pdf(
        output_path,
        college_name=college_name,
        library_name=library_name,
        receipt_title="BOOK ISSUE RECEIPT",
        receipt_number=tx.transaction_code,
        fields=fields,
        footer_note="Please return or renew the book on or before the due date to avoid overdue fines.",
    )
