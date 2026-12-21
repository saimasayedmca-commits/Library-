"""
Book Reservation waiting-list, expiry, cancellation, and availability notification service.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import joinedload

from database.connection import session_scope
from database.models import BookCopy, BookTitle, Notification, Reservation, Student
from services.auth_service import log_audit
from services.circulation_service import check_access_policy
from services.settings_service import get_int_setting
from utils.helpers import generate_code
from utils.security import UserSession


def create_reservation(
    actor: Optional[UserSession],
    *,
    student_identifier: str,
    book_title_id: int,
    notes: str = "",
) -> Reservation:
    s_ident = (student_identifier or "").strip()
    if not s_ident:
        raise ValueError("Student ID or barcode is required.")

    with session_scope() as session:
        student = session.scalar(
            select(Student)
            .options(joinedload(Student.course))
            .where(or_(Student.barcode == s_ident, Student.student_id == s_ident, Student.roll_number == s_ident))
        )
        if not student:
            raise ValueError(f"Student not found for '{s_ident}'.")
        if student.membership_status != "Active":
            raise ValueError("Student membership is not Active.")

        bt = session.scalar(
            select(BookTitle)
            .options(joinedload(BookTitle.allowed_courses), joinedload(BookTitle.course_collection), joinedload(BookTitle.copies))
            .where(BookTitle.id == book_title_id)
        )
        if not bt:
            raise ValueError("Book title not found.")

        allowed, reason = check_access_policy(student, bt)
        if not allowed:
            raise ValueError(reason)

        # Check reservation limit per course
        active_res_count = session.scalar(
            select(func.count(Reservation.id)).where(
                Reservation.student_id == student.id,
                Reservation.status.in_(["Waiting", "Ready"]),
            )
        ) or 0
        limit = student.course.reservation_limit if student.course else 2
        if active_res_count >= limit:
            raise ValueError(f"Reservation limit reached ({active_res_count}/{limit}) for course {student.course.code}.")

        dup = session.scalar(
            select(Reservation).where(
                Reservation.student_id == student.id,
                Reservation.book_title_id == book_title_id,
                Reservation.status.in_(["Waiting", "Ready"]),
            )
        )
        if dup:
            raise ValueError("This student already has an active reservation for this title.")

        # Priority order
        max_prio = session.scalar(
            select(func.coalesce(func.max(Reservation.priority_order), 0)).where(
                Reservation.book_title_id == book_title_id,
                Reservation.status.in_(["Waiting", "Ready"]),
            )
        ) or 0

        # If a copy happens to be Available right now, mark Ready & hold copy; else Waiting
        avail_copy = next((c for c in bt.copies if c.status == "Available"), None)
        hold_hours = get_int_setting("reservation_expiry_hours", 48)
        now = datetime.now(timezone.utc)

        res = Reservation(
            reservation_code=generate_code("RES"),
            student_id=student.id,
            book_title_id=book_title_id,
            book_copy_id=avail_copy.id if avail_copy else None,
            reserved_at=now,
            expires_at=(now + timedelta(hours=hold_hours)) if avail_copy else None,
            notified_at=now if avail_copy else None,
            status="Ready" if avail_copy else "Waiting",
            priority_order=int(max_prio) + 1,
            notes=notes.strip() or None,
            created_by_user_id=actor.user_id if actor else None,
        )
        if avail_copy:
            avail_copy.status = "Reserved"
        session.add(res)
        session.flush()
        log_audit(
            session,
            actor,
            "RESERVATION_CREATED",
            "Reservation",
            res.id,
            {"code": res.reservation_code, "student_id": student.student_id, "title": bt.title, "status": res.status},
        )
        return res


def expire_stale_reservations() -> int:
    """Release expired Ready reservations back to Available or next Waiting member."""
    now = datetime.now(timezone.utc)
    expired_count = 0
    with session_scope() as session:
        stale = session.scalars(
            select(Reservation)
            .options(joinedload(Reservation.book_copy))
            .where(
                Reservation.status == "Ready",
                Reservation.expires_at != None,
                Reservation.expires_at < now,
            )
        ).all()
        for res in stale:
            res.status = "Expired"
            expired_count += 1
            if res.book_copy and res.book_copy.status == "Reserved":
                next_wait = session.scalar(
                    select(Reservation)
                    .where(Reservation.book_title_id == res.book_title_id, Reservation.status == "Waiting")
                    .order_by(Reservation.priority_order, Reservation.reserved_at)
                )
                if next_wait:
                    hold_hours = get_int_setting("reservation_expiry_hours", 48)
                    next_wait.status = "Ready"
                    next_wait.book_copy_id = res.book_copy_id
                    next_wait.notified_at = now
                    next_wait.expires_at = now + timedelta(hours=hold_hours)
                else:
                    res.book_copy.status = "Available"
        return expired_count


def cancel_reservation(actor: Optional[UserSession], reservation_id: int) -> None:
    with session_scope() as session:
        res = session.scalar(
            select(Reservation).options(joinedload(Reservation.book_copy)).where(Reservation.id == reservation_id)
        )
        if not res:
            raise ValueError("Reservation not found.")
        if res.status not in ("Waiting", "Ready"):
            raise ValueError(f"Reservation is already '{res.status}'.")

        was_ready = res.status == "Ready"
        res.status = "Cancelled"
        if was_ready and res.book_copy and res.book_copy.status == "Reserved":
            next_wait = session.scalar(
                select(Reservation)
                .where(Reservation.book_title_id == res.book_title_id, Reservation.status == "Waiting")
                .order_by(Reservation.priority_order, Reservation.reserved_at)
            )
            if next_wait:
                hold_hours = get_int_setting("reservation_expiry_hours", 48)
                now = datetime.now(timezone.utc)
                next_wait.status = "Ready"
                next_wait.book_copy_id = res.book_copy_id
                next_wait.notified_at = now
                next_wait.expires_at = now + timedelta(hours=hold_hours)
            else:
                res.book_copy.status = "Available"

        log_audit(session, actor, "RESERVATION_CANCELLED", "Reservation", res.id, {"code": res.reservation_code})


def list_reservations(status_filter: Optional[str] = None, query: str = "") -> List[Reservation]:
    expire_stale_reservations()
    with session_scope() as session:
        stmt = (
            select(Reservation)
            .join(Student, Reservation.student_id == Student.id)
            .join(BookTitle, Reservation.book_title_id == BookTitle.id)
            .options(
                joinedload(Reservation.student).joinedload(Student.course),
                joinedload(Reservation.book_title).joinedload(BookTitle.author),
                joinedload(Reservation.book_copy),
            )
            .order_by(desc(Reservation.reserved_at))
        )
        if status_filter and status_filter != "All":
            stmt = stmt.where(Reservation.status == status_filter)
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    Reservation.reservation_code.ilike(like),
                    Student.full_name.ilike(like),
                    Student.student_id.ilike(like),
                    BookTitle.title.ilike(like),
                )
            )
        return list(session.scalars(stmt).unique().all())
