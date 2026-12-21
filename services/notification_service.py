"""
Internal application notification center for overdue books, failed emails,
low inventory, pending reservations, and backup reminders.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import List

from sqlalchemy import desc, func, select

from database.connection import session_scope
from database.models import BookCopy, BookTitle, EmailQueue, IssueTransaction, Notification, Reservation
from services.settings_service import get_int_setting, get_setting


def refresh_system_notifications() -> None:
    """Inspect current database state and add unread operational alerts when needed (deduplicated)."""
    today = date.today()
    low_thresh = get_int_setting("low_stock_threshold", 1)

    with session_scope() as session:
        def _exists_unread(notif_type: str) -> bool:
            return (
                session.scalar(
                    select(Notification.id).where(
                        Notification.notif_type == notif_type,
                        Notification.is_read == False,
                    ).limit(1)
                )
                is not None
            )

        # 1. Overdue books alert
        overdue_cnt = int(
            session.scalar(
                select(func.count(IssueTransaction.id)).where(
                    IssueTransaction.status.in_(["Issued", "Overdue"]),
                    IssueTransaction.due_date < today,
                )
            )
            or 0
        )
        if overdue_cnt > 0 and not _exists_unread("Overdue"):
            session.add(
                Notification(
                    notif_type="Overdue",
                    title="Overdue Books Alert",
                    message=f"There are currently {overdue_cnt} overdue book(s) requiring follow-up.",
                    severity="warning",
                )
            )

        # 2. Failed emails alert
        failed_cnt = int(
            session.scalar(select(func.count(EmailQueue.id)).where(EmailQueue.status.in_(["Failed", "Bounced"]))) or 0
        )
        if failed_cnt > 0 and not _exists_unread("FailedEmail"):
            session.add(
                Notification(
                    notif_type="FailedEmail",
                    title="Failed / Bounced Emails",
                    message=f"{failed_cnt} email(s) failed or bounced in Email Center.",
                    severity="error",
                )
            )

        # 3. Pending reservations
        ready_res = int(
            session.scalar(select(func.count(Reservation.id)).where(Reservation.status == "Ready")) or 0
        )
        if ready_res > 0 and not _exists_unread("ReservationReady"):
            session.add(
                Notification(
                    notif_type="ReservationReady",
                    title="Reservations Ready for Pickup",
                    message=f"{ready_res} reserved book(s) are waiting at the desk for pickup.",
                    severity="info",
                )
            )

        # 4. Low inventory titles (only if library has titles)
        titles = session.scalars(select(BookTitle)).all()
        if titles:
            low_titles = 0
            for t in titles:
                avail = int(
                    session.scalar(
                        select(func.count(BookCopy.id)).where(
                            BookCopy.book_title_id == t.id, BookCopy.status == "Available"
                        )
                    )
                    or 0
                )
                if avail <= low_thresh:
                    low_titles += 1
            if low_titles > 0 and not _exists_unread("LowInventory"):
                session.add(
                    Notification(
                        notif_type="LowInventory",
                        title="Low Available Stock",
                        message=f"{low_titles} book title(s) have <= {low_thresh} available copy/copies.",
                        severity="info",
                    )
                )

        # 5. Backup reminder if never backed up or > 7 days old
        last_bk = get_setting("last_backup_at", "").strip()
        remind_bk = False
        if not last_bk:
            remind_bk = True
        else:
            try:
                if (datetime.now() - datetime.fromisoformat(last_bk)).days >= 7:
                    remind_bk = True
            except Exception:
                remind_bk = True
        if remind_bk and not _exists_unread("BackupReminder"):
            session.add(
                Notification(
                    notif_type="BackupReminder",
                    title="Database Backup Recommended",
                    message="Create a local MySQL database backup in System Settings -> Backup & Restore.",
                    severity="warning",
                )
            )


def get_unread_count() -> int:
    with session_scope() as session:
        return int(session.scalar(select(func.count(Notification.id)).where(Notification.is_read == False)) or 0)


def list_notifications(limit: int = 50) -> List[Notification]:
    with session_scope() as session:
        return list(
            session.scalars(select(Notification).order_by(Notification.is_read, desc(Notification.created_at)).limit(limit)).all()
        )


def mark_all_read() -> None:
    with session_scope() as session:
        for n in session.scalars(select(Notification).where(Notification.is_read == False)).all():
            n.is_read = True
