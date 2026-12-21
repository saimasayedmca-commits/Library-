"""
Tests for Email Queue & Failure Handling (TEST 11), Persistence Across Reopen (TEST 12),
and Backup & Safe Restore (TEST 13).
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from sqlalchemy import select

from config import SMTPConfig, save_smtp_config
from database.connection import dispose_engine, init_engine, session_scope
from database.models import AcademicYear, Category, Course, Membership
from services.backup_service import create_backup, restore_backup, verify_backup_file
from services.email_service import (
    enqueue_emails_for_students,
    list_email_history,
    list_email_queue,
    process_email_queue,
    retry_failed_emails,
)
from services.student_service import create_student, delete_student_safely, search_students


def test_email_sending_and_failure_handling(isolated_env):
    """TEST 11: Verify queued -> Failed when SMTP unconfigured, and Sent_Accepted (not falsely Delivered) when SMTP accepts."""
    admin = isolated_env["admin"]
    with session_scope() as s:
        mca_id = s.scalar(select(Course.id).where(Course.code == "MCA"))
        ay_id = s.scalar(select(AcademicYear.id).where(AcademicYear.is_current == True))
        mem_id = s.scalar(select(Membership.id).where(Membership.name == "Regular Student"))

    stu = create_student(
        admin,
        student_id="MCA-401",
        roll_number="26MCA401",
        full_name="Meera Krishnan",
        course_id=mca_id,
        semester_id=None,
        academic_year_id=ay_id,
        membership_id=mem_id,
        admission_year=2026,
        email="meera@college.edu",
    )
    queued, skipped = enqueue_emails_for_students(
        admin, students=[stu], email_type="Overdue Reminder", subject="", body_template=""
    )
    assert queued == 1 and not skipped

    # Without SMTP configured -> fails gracefully without crashing app
    res_fail = process_email_queue(admin)
    assert res_fail["failed"] == 1
    assert res_fail["accepted_by_server"] == 0
    assert list_email_queue(status_filter="Failed")[0].last_error is not None

    # Configure SMTP and mock SMTP transport acceptance
    smtp_cfg = SMTPConfig(
        enabled=True,
        host="smtp.example.com",
        port=587,
        use_tls=True,
        username="lib@example.com",
        sender_name="College Library",
        sender_email="lib@example.com",
    )
    smtp_cfg.password = "secret-app-password"
    save_smtp_config(smtp_cfg)

    mock_smtp = MagicMock()
    mock_smtp.sendmail.return_value = {}
    with patch("smtplib.SMTP", return_value=mock_smtp):
        res_ok = retry_failed_emails(admin)

    assert res_ok["accepted_by_server"] == 1
    assert res_ok["failed"] == 0
    hist = list_email_history()
    assert hist[0].status == "Sent_Accepted"  # Explicitly NOT claiming Delivered without DSN/webhook


def test_persistence_across_reopen_and_backup_restore(isolated_env):
    """TEST 12 & TEST 13: Verify records survive DB close/reopen, and backup -> mutate -> restore restores original data."""
    admin = isolated_env["admin"]
    db_uri = isolated_env["db_uri"]
    with session_scope() as s:
        mca_id = s.scalar(select(Course.id).where(Course.code == "MCA"))
        ay_id = s.scalar(select(AcademicYear.id).where(AcademicYear.is_current == True))
        mem_id = s.scalar(select(Membership.id).where(Membership.name == "Regular Student"))

    stu = create_student(
        admin,
        student_id="MCA-501",
        roll_number="26MCA501",
        full_name="Vikram Joshi",
        course_id=mca_id,
        semester_id=None,
        academic_year_id=ay_id,
        membership_id=mem_id,
        admission_year=2026,
    )

    # TEST 12: Close engine completely and reopen
    dispose_engine()
    init_engine(db_uri=db_uri)
    persisted = search_students(query="MCA-501")
    assert len(persisted) == 1
    assert persisted[0].full_name == "Vikram Joshi"

    # TEST 13: Create verified backup, delete student, restore backup, verify Vikram is back!
    bk_path = create_backup(admin, label="test")
    ok, msg = verify_backup_file(bk_path)
    assert ok, msg

    delete_student_safely(admin, stu.id)
    assert len(search_students(query="MCA-501")) == 0

    safety_snap = restore_backup(admin, bk_path)
    assert safety_snap.exists()
    init_engine(db_uri=db_uri)
    restored = search_students(query="MCA-501")
    assert len(restored) == 1
    assert restored[0].full_name == "Vikram Joshi"
