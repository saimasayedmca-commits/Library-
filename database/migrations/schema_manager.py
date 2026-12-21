"""
Safe schema creation, versioned migrations, and initial reference data seeding.
Never drops existing tables or overwrites existing records on startup.
"""
from __future__ import annotations

import json

from datetime import date, datetime, timezone

from decimal import Decimal
from typing import List

from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from database.connection import get_engine, session_scope
from database.models import (
    AcademicYear,
    ApplicationSetting,
    Base,
    BookAccessPolicy,
    Category,
    Course,
    Department,
    Membership,
    Role,
    SchemaMigration,
    Semester,
    User,
)

CURRENT_SCHEMA_VERSION = "001_initial_schema"


def initialize_schema_and_seed(engine: Engine | None = None) -> None:
    """
    Create missing tables safely (never drops existing tables), record schema version,
    and seed static reference/lookup data if empty.
    """
    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)

    with session_scope() as session:
        _record_migration(session, CURRENT_SCHEMA_VERSION, "Initial LibraryPro relational schema")
        _seed_roles(session)
        _seed_access_policies(session)
        _seed_academic_years(session)
        _seed_departments_and_courses(session)
        _seed_memberships(session)
        _seed_categories(session)
        _seed_application_settings(session)


def _record_migration(session: Session, version: str, name: str) -> None:
    exists = session.scalar(select(SchemaMigration).where(SchemaMigration.version == version))
    if not exists:
        session.add(SchemaMigration(version=version, name=name, applied_at=datetime.now(timezone.utc)))


def _seed_roles(session: Session) -> None:
    default_roles = [
        {
            "name": "Administrator",
            "description": "Full access to all library modules, settings, users, and backups.",
            "permissions": {
                "all": True,
                "manage_users": True,
                "manage_settings": True,
                "manage_backups": True,
                "waive_fines": True,
                "delete_records": True,
            },
        },
        {
            "name": "Librarian",
            "description": "Standard librarian access for circulation, catalog, members, fines, reports, and email.",
            "permissions": {
                "all": False,
                "dashboard": True,
                "books": True,
                "students": True,
                "courses": True,
                "circulation": True,
                "reservations": True,
                "fines": True,
                "reports": True,
                "email_center": True,
                "barcodes": True,
                "inventory": True,
                "ebooks": True,
                "manage_users": False,
                "manage_settings": False,
                "manage_backups": False,
            },
        },
        {
            "name": "Assistant Librarian",
            "description": "Circulation desk, catalog lookup, member lookup, and barcode scanning.",
            "permissions": {
                "all": False,
                "dashboard": True,
                "books": True,
                "students": True,
                "circulation": True,
                "reservations": True,
                "fines": True,
                "barcodes": True,
                "reports": True,
                "manage_users": False,
                "manage_settings": False,
            },
        },
    ]
    for r in default_roles:
        existing = session.scalar(select(Role).where(Role.name == r["name"]))
        if not existing:
            session.add(
                Role(
                    name=r["name"],
                    description=r["description"],
                    permissions_json=json.dumps(r["permissions"]),
                    is_system=True,
                )
            )


def _seed_access_policies(session: Session) -> None:
    policies = [
        (
            "ALL_COURSES",
            "All Courses",
            "Any active student or faculty member from any course may borrow this book.",
        ),
        (
            "SELECTED_COURSES",
            "Selected Courses",
            "Only students belonging to the specifically selected courses may borrow this book.",
        ),
        (
            "OWN_COURSE_ONLY",
            "Own Course Only",
            "Only students belonging to the book's own course collection may borrow this book.",
        ),
        (
            "REFERENCE_ONLY",
            "Reference Only",
            "In-library reference only; cannot be issued for outside borrowing.",
        ),
    ]
    for code, name, desc in policies:
        if not session.get(BookAccessPolicy, code):
            session.add(BookAccessPolicy(code=code, name=name, description=desc))


def _seed_academic_years(session: Session) -> None:
    if session.scalar(select(AcademicYear.id).limit(1)) is not None:
        return
    years = [
        AcademicYear(
            year_label="2025-26",
            start_date=date(2025, 6, 1),
            end_date=date(2026, 5, 31),
            is_current=False,
            is_active=True,
        ),
        AcademicYear(
            year_label="2026-27",
            start_date=date(2026, 6, 1),
            end_date=date(2027, 5, 31),
            is_current=True,
            is_active=True,
        ),
    ]
    session.add_all(years)


def _seed_departments_and_courses(session: Session) -> None:
    if session.scalar(select(Course.id).limit(1)) is not None:
        return

    dept_specs = [
        ("PU", "Pre-University Studies", "Pre-University College wing"),
        ("CS", "Computer Applications & IT", "BCA and MCA programs"),
        ("MGMT", "Commerce & Management", "BBA and MBA programs"),
        ("FAC", "Faculty & Research", "College teaching faculty and staff"),
    ]
    depts = {}
    for code, name, desc in dept_specs:
        d = session.scalar(select(Department).where(Department.code == code))
        if not d:
            d = Department(code=code, name=name, description=desc, is_active=True)
            session.add(d)
            session.flush()
        depts[code] = d

    course_specs = [
        ("PUC", "Pre-University Course (PUC)", "PU", 2, 2, 2, 14, 1, Decimal("2.00"), 2, ["I PUC", "II PUC"]),
        ("BBA", "Bachelor of Business Administration", "MGMT", 3, 6, 3, 14, 1, Decimal("2.00"), 2, None),
        ("BCA", "Bachelor of Computer Applications", "CS", 3, 6, 4, 14, 2, Decimal("2.00"), 2, None),
        ("MCA", "Master of Computer Applications", "CS", 2, 4, 5, 21, 2, Decimal("3.00"), 3, None),
        ("MBA", "Master of Business Administration", "MGMT", 2, 4, 5, 21, 2, Decimal("3.00"), 3, None),
        ("FACULTY", "College Faculty", "FAC", 1, 1, 10, 45, 3, Decimal("0.00"), 5, ["Faculty"]),
    ]
    for code, name, dcode, dur, sems, max_b, days, ren, fine, res_lim, custom_names in course_specs:
        c = Course(
            code=code,
            name=name,
            department_id=depts[dcode].id,
            duration_years=dur,
            total_semesters=sems,
            max_books_allowed=max_b,
            loan_period_days=days,
            max_renewals=ren,
            fine_per_day=fine,
            reservation_limit=res_lim,
            is_active=True,
        )
        session.add(c)
        session.flush()
        for i in range(1, sems + 1):
            sem_name = custom_names[i - 1] if custom_names and i <= len(custom_names) else f"Semester {i}"
            session.add(Semester(course_id=c.id, semester_number=i, name=sem_name, is_active=True))


def _seed_memberships(session: Session) -> None:
    if session.scalar(select(Membership.id).limit(1)) is not None:
        return
    session.add_all(
        [
            Membership(
                name="Regular Student",
                max_books_override=None,
                loan_period_override=None,
                fine_multiplier=Decimal("1.00"),
                description="Follows course default borrowing limit and loan period.",
                is_active=True,
            ),
            Membership(
                name="Merit / Honors Student",
                max_books_override=6,
                loan_period_override=21,
                fine_multiplier=Decimal("1.00"),
                description="Extended borrowing allowance for merit/honors students.",
                is_active=True,
            ),
            Membership(
                name="Faculty Member",
                max_books_override=10,
                loan_period_override=45,
                fine_multiplier=Decimal("0.00"),
                description="Faculty extended circulation privileges.",
                is_active=True,
            ),
        ]
    )


def _seed_categories(session: Session) -> None:
    if session.scalar(select(Category.id).limit(1)) is not None:
        return
    cats = [
        ("Computer Science", "#3B82F6", "Programming, AI, Databases, Systems"),
        ("Management & Commerce", "#10B981", "Finance, Accounting, Marketing, HR"),
        ("Science & Mathematics", "#8B5CF6", "Physics, Chemistry, Mathematics, Statistics"),
        ("Reference", "#F59E0B", "Encyclopedias, Dictionaries, Handbooks"),
        ("Literature & Fiction", "#EC4899", "Novels, Essays, Biographies"),
        ("Competitive & General", "#64748B", "Aptitude, Entrance Exams, General Knowledge"),
    ]
    for name, color, desc in cats:
        session.add(Category(name=name, color_hex=color, description=desc))


def _seed_application_settings(session: Session) -> None:
    defaults = [
        ("college_name", "National College of Arts, Science & Management", "str", "Official college name on reports & ID cards"),
        ("library_name", "Central College Library", "str", "Library header name"),
        ("college_logo_path", "", "str", "Path to college logo image"),
        ("currency_symbol", "₹", "str", "Currency symbol for fines and prices"),
        ("default_fine_per_day", "2.00", "decimal", "Fallback daily overdue fine"),
        ("allow_partial_fine_payment", "true", "bool", "Allow partial fine payments"),
        ("reservation_expiry_hours", "48", "int", "Hours a ready reservation is held before expiring"),
        ("barcode_prefix_book", "LPB", "str", "Auto-generated prefix for book copy barcodes"),
        ("barcode_prefix_student", "LPS", "str", "Auto-generated prefix for student barcodes"),
        ("barcode_format", "code128", "str", "Default barcode symbology"),
        ("enable_ebooks_module", "true", "bool", "Show E-Books module in navigation and dashboard"),
        ("enable_sms_module", "false", "bool", "SMS gateway disabled until provider configured"),
        ("auto_backup_enabled", "true", "bool", "Automatically back up database on schedule while running"),
        ("auto_backup_interval_hours", "24", "int", "Auto-backup interval in hours"),
        ("backup_folder", "", "str", "Custom backup folder path (blank = default AppData/backups)"),
        ("last_backup_at", "", "str", "ISO timestamp of last successful database backup"),
        ("theme_mode", "light", "str", "UI theme: light or dark"),
        ("printer_name", "", "str", "Default Windows printer name"),
        ("low_stock_threshold", "1", "int", "Available copies threshold for low-inventory alerts"),
    ]
    for key, val, vtype, desc in defaults:
        if not session.scalar(select(ApplicationSetting).where(ApplicationSetting.setting_key == key)):
            session.add(
                ApplicationSetting(
                    setting_key=key,
                    setting_value=val,
                    value_type=vtype,
                    description=desc,
                )
            )


def has_any_admin_user(engine: Engine | None = None) -> bool:
    """Return True if at least one user exists (determines first-run admin setup)."""
    with session_scope() as session:
        return session.scalar(select(User.id).limit(1)) is not None


def export_mysql_ddl(target_path: str) -> None:
    """Generate a clean MySQL 8.0 DDL SQL script from SQLAlchemy metadata for Workbench."""
    from sqlalchemy.dialects import mysql
    dialect = mysql.dialect()
    lines: List[str] = [
        "-- LibraryPro MySQL 8.0 Schema Creation Script",
        "-- Run in MySQL Workbench or let LibraryPro First-Run Setup execute automatically.",
        "CREATE DATABASE IF NOT EXISTS `librarypro_db` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;",
        "USE `librarypro_db`;",
        "",
    ]
    from sqlalchemy.schema import CreateTable, CreateIndex
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=dialect)).strip()
        lines.append(f"{ddl} ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;")
        for idx in table.indexes:
            idx_ddl = str(CreateIndex(idx).compile(dialect=dialect)).strip()
            lines.append(f"{idx_ddl};")
        lines.append("")
    with open(target_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
