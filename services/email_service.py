"""
Dedicated Email Center service with SMTP configuration, queueing, targeting
(individual, course, selected students, all students), retry handling, and accurate
status differentiation (Queued, Sent_Accepted, Delivered, Bounced, Failed).
Never exposes SMTP passwords in UI logs or audit logs.
"""
from __future__ import annotations

import smtplib
import socket
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, List, Optional, Tuple

from sqlalchemy import desc, select
from sqlalchemy.orm import joinedload

from config import SMTPConfig, load_smtp_config, save_smtp_config
from database.connection import session_scope
from database.models import (
    BookCopy,
    EmailHistory,
    EmailQueue,
    FineTransaction,
    IssueTransaction,
    Notification,
    Student,
)
from services.auth_service import log_audit
from services.settings_service import get_setting
from utils.helpers import get_logger
from utils.security import UserSession
from utils.validators import validate_email

logger = get_logger("EmailService")

EMAIL_TYPES = [
    "Book Issue Confirmation",
    "Book Return Confirmation",
    "Upcoming Due-Date Reminder",
    "Overdue Reminder",
    "Fine Notification",
    "Reservation Notification",
    "General Library Announcement",
]


def test_smtp_connection(cfg: SMTPConfig) -> Tuple[bool, str]:
    """Verify SMTP server reachability and credentials without sending an email."""
    if not cfg.host:
        return False, "SMTP host is required."
    try:
        if cfg.use_ssl:
            server = smtplib.SMTP_SSL(cfg.host, int(cfg.port), timeout=10)
        else:
            server = smtplib.SMTP(cfg.host, int(cfg.port), timeout=10)
            server.ehlo()
            if cfg.use_tls:
                server.starttls()
                server.ehlo()
        if cfg.username:
            server.login(cfg.username, cfg.password)
        server.quit()
        return True, f"SMTP connection & authentication succeeded ({cfg.host}:{cfg.port})."
    except smtplib.SMTPAuthenticationError:
        return False, "SMTP authentication failed. Check username or app password."
    except (socket.timeout, OSError) as exc:
        return False, f"Network/SMTP unreachable (offline or blocked port): {exc}"
    except Exception as exc:
        return False, f"SMTP error: {exc}"


def render_email_preview(email_type: str, student: Optional[Student], custom_subject: str = "", custom_body: str = "") -> Tuple[str, str]:
    college = get_setting("college_name", "College Library")
    library = get_setting("library_name", "Central Library")
    sname = student.full_name if student else "Student"
    sid = student.student_id if student else "STU-ID"
    course = student.course.code if (student and student.course) else "Course"

    if custom_subject.strip() and custom_body.strip():
        body = custom_body.replace("{student_name}", sname).replace("{student_id}", sid).replace("{course}", course)
        return custom_subject.strip(), body

    templates = {
        "Book Issue Confirmation": (
            f"[{library}] Book Issue Confirmation",
            f"Dear {sname} ({sid}, {course}),\n\nYour library book issue has been recorded.\nPlease return or renew on or before the due date.\n\nRegards,\n{library}\n{college}",
        ),
        "Book Return Confirmation": (
            f"[{library}] Book Return Confirmation",
            f"Dear {sname} ({sid}, {course}),\n\nThank you for returning your library book.\n\nRegards,\n{library}\n{college}",
        ),
        "Upcoming Due-Date Reminder": (
            f"[{library}] Upcoming Book Due-Date Reminder",
            f"Dear {sname} ({sid}, {course}),\n\nThis is a friendly reminder that one or more borrowed library books are due soon. Please return or renew them on time to avoid overdue fines.\n\nRegards,\n{library}\n{college}",
        ),
        "Overdue Reminder": (
            f"[{library}] OVERDUE Book Notice",
            f"Dear {sname} ({sid}, {course}),\n\nYou have overdue library book(s). Daily overdue fines are accruing. Kindly return the book(s) to the library desk immediately.\n\nRegards,\n{library}\n{college}",
        ),
        "Fine Notification": (
            f"[{library}] Outstanding Library Fine Notice",
            f"Dear {sname} ({sid}, {course}),\n\nYou have an unpaid library fine on your account. Please settle the balance at the library counter.\n\nRegards,\n{library}\n{college}",
        ),
        "Reservation Notification": (
            f"[{library}] Reserved Book Available for Pickup",
            f"Dear {sname} ({sid}, {course}),\n\nYour reserved book is now available at the circulation desk. Please collect it before your hold expires.\n\nRegards,\n{library}\n{college}",
        ),
        "General Library Announcement": (
            f"[{library}] Library Announcement",
            f"Dear {sname},\n\n{custom_body or 'Please take note of this important library announcement.'}\n\nRegards,\n{library}\n{college}",
        ),
    }
    return templates.get(email_type, (f"[{library}] Notification", custom_body or "Library Notification"))


def enqueue_emails_for_students(
    actor: Optional[UserSession],
    *,
    students: List[Student],
    email_type: str,
    subject: str,
    body_template: str,
) -> Tuple[int, List[str]]:
    """Queue emails for a list of students; skips students without valid email addresses."""
    queued = 0
    skipped: List[str] = []

    with session_scope() as session:
        for stu in students:
            if not stu.email:
                skipped.append(f"{stu.student_id} ({stu.full_name}): no email address")
                continue
            try:
                valid_email = validate_email(stu.email, required=True)
            except ValueError as exc:
                skipped.append(f"{stu.student_id}: {exc}")
                continue

            subj, body = render_email_preview(email_type, stu, subject, body_template)
            item = EmailQueue(
                student_id=stu.id,
                recipient_email=valid_email,
                recipient_name=stu.full_name,
                email_type=email_type,
                subject=subj,
                body_text=body,
                status="Queued",
                retry_count=0,
                scheduled_at=datetime.now(timezone.utc),
                created_by_user_id=actor.user_id if actor else None,
            )
            session.add(item)
            queued += 1

        log_audit(
            session,
            actor,
            "EMAILS_QUEUED",
            "EmailQueue",
            None,
            {"email_type": email_type, "queued_count": queued, "skipped_count": len(skipped)},
        )
    return queued, skipped


def process_email_queue(actor: Optional[UserSession] = None, queue_ids: Optional[List[int]] = None) -> Dict[str, int]:
    """
    Attempt to send Queued (or specified) emails via configured SMTP.
    Accurately marks SMTP acceptance as 'Sent_Accepted' (NOT 'Delivered' unless provider webhook/DSN confirms)
    and failures as 'Failed' with sanitized error messages.
    """
    cfg = load_smtp_config()
    stats = {"accepted_by_server": 0, "failed": 0}

    with session_scope() as session:
        stmt = select(EmailQueue).where(EmailQueue.status == "Queued")
        if queue_ids:
            stmt = select(EmailQueue).where(EmailQueue.id.in_(queue_ids))
        items = list(session.scalars(stmt.order_by(EmailQueue.id)).all())
        if not items:
            return stats

        if not cfg.enabled or not cfg.host or not cfg.sender_email:
            err_msg = "SMTP email service is disabled or not configured in Settings / Email Center."
            for item in items:
                item.status = "Failed"
                item.retry_count += 1
                item.last_error = err_msg
                session.add(
                    EmailHistory(
                        email_queue_id=item.id,
                        student_id=item.student_id,
                        recipient_email=item.recipient_email,
                        email_type=item.email_type,
                        subject=item.subject,
                        status="Failed",
                        provider_response=err_msg,
                    )
                )
                stats["failed"] += 1
            session.add(
                Notification(
                    notif_type="FailedEmail",
                    title="Emails Failed to Send",
                    message=f"{len(items)} queued email(s) failed because SMTP is not enabled/configured.",
                    severity="warning",
                )
            )
            return stats

        server = None
        connect_error: Optional[str] = None
        try:
            if cfg.use_ssl:
                server = smtplib.SMTP_SSL(cfg.host, int(cfg.port), timeout=12)
            else:
                server = smtplib.SMTP(cfg.host, int(cfg.port), timeout=12)
                server.ehlo()
                if cfg.use_tls:
                    server.starttls()
                    server.ehlo()
            if cfg.username:
                server.login(cfg.username, cfg.password)
        except Exception as exc:
            connect_error = f"SMTP connection/auth failed: {exc}"
            logger.warning("SMTP failure (credentials redacted): %s", connect_error)

        for item in items:
            if connect_error:
                item.status = "Failed"
                item.retry_count += 1
                item.last_error = connect_error
                session.add(
                    EmailHistory(
                        email_queue_id=item.id,
                        student_id=item.student_id,
                        recipient_email=item.recipient_email,
                        email_type=item.email_type,
                        subject=item.subject,
                        status="Failed",
                        provider_response=connect_error,
                    )
                )
                stats["failed"] += 1
                continue

            try:
                msg = MIMEMultipart("alternative")
                msg["Subject"] = item.subject
                msg["From"] = f"{cfg.sender_name} <{cfg.sender_email}>"
                msg["To"] = item.recipient_email
                msg.attach(MIMEText(item.body_text, "plain", "utf-8"))
                if item.body_html:
                    msg.attach(MIMEText(item.body_html, "html", "utf-8"))

                refused = server.sendmail(cfg.sender_email, [item.recipient_email], msg.as_string())
                if refused:
                    item.status = "Bounced"
                    item.last_error = f"Recipient refused by SMTP server: {refused}"
                    hist_status = "Bounced"
                    resp = item.last_error
                    stats["failed"] += 1
                else:
                    # Explicitly mark as Sent_Accepted (SMTP 250 OK) — NOT falsely claiming end-to-end Delivered
                    item.status = "Sent_Accepted"
                    item.sent_at = datetime.now(timezone.utc)
                    item.last_error = None
                    hist_status = "Sent_Accepted"
                    resp = "Accepted by SMTP server (250 OK). Final inbox delivery depends on recipient mail server."
                    stats["accepted_by_server"] += 1

                session.add(
                    EmailHistory(
                        email_queue_id=item.id,
                        student_id=item.student_id,
                        recipient_email=item.recipient_email,
                        email_type=item.email_type,
                        subject=item.subject,
                        status=hist_status,
                        provider_response=resp,
                    )
                )
            except Exception as exc:
                item.status = "Failed"
                item.retry_count += 1
                item.last_error = str(exc)
                session.add(
                    EmailHistory(
                        email_queue_id=item.id,
                        student_id=item.student_id,
                        recipient_email=item.recipient_email,
                        email_type=item.email_type,
                        subject=item.subject,
                        status="Failed",
                        provider_response=str(exc),
                    )
                )
                stats["failed"] += 1

        if server is not None:
            try:
                server.quit()
            except Exception:
                pass

        if stats["failed"] > 0:
            session.add(
                Notification(
                    notif_type="FailedEmail",
                    title="Email Delivery Warnings",
                    message=f"{stats['failed']} email(s) failed or bounced during sending.",
                    severity="warning",
                )
            )
        log_audit(session, actor, "EMAIL_QUEUE_PROCESSED", "EmailQueue", None, stats)
    return stats


def retry_failed_emails(actor: Optional[UserSession] = None) -> Dict[str, int]:
    with session_scope() as session:
        failed_ids = list(
            session.scalars(select(EmailQueue.id).where(EmailQueue.status.in_(["Failed", "Bounced"]))).all()
        )
        for fid in failed_ids:
            q = session.get(EmailQueue, fid)
            if q:
                q.status = "Queued"
    if not failed_ids:
        return {"accepted_by_server": 0, "failed": 0}
    return process_email_queue(actor, queue_ids=failed_ids)


def list_email_queue(status_filter: Optional[str] = None, limit: int = 200) -> List[EmailQueue]:
    with session_scope() as session:
        stmt = select(EmailQueue).order_by(desc(EmailQueue.created_at))
        if status_filter and status_filter != "All":
            stmt = stmt.where(EmailQueue.status == status_filter)
        return list(session.scalars(stmt.limit(limit)).all())


def list_email_history(status_filter: Optional[str] = None, limit: int = 200) -> List[EmailHistory]:
    with session_scope() as session:
        stmt = select(EmailHistory).order_by(desc(EmailHistory.event_at))
        if status_filter and status_filter != "All":
            stmt = stmt.where(EmailHistory.status == status_filter)
        return list(session.scalars(stmt.limit(limit)).all())
