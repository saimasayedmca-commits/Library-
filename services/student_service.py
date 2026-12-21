"""
Student & Member management service, including barcode lookup/registration,
safe membership deactivation, Excel import/export, and duplicate prevention.
"""
from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from config import get_app_data_dir
from database.connection import session_scope
from database.models import (
    AcademicYear,
    Course,
    FineTransaction,
    IssueTransaction,
    Membership,
    Semester,
    Student,
)
from services.auth_service import log_audit
from services.barcode_service import generate_unique_barcode, is_barcode_in_use
from services.settings_service import get_setting
from utils.excel_export import export_tabular_excel, read_excel_rows
from utils.security import UserSession
from utils.validators import parse_positive_int, require_non_empty, validate_barcode, validate_email, validate_phone


def list_memberships() -> List[Membership]:
    with session_scope() as session:
        return list(session.scalars(select(Membership).where(Membership.is_active == True).order_by(Membership.id)).all())


def lookup_student_by_barcode(barcode_value: str) -> Optional[Student]:
    """Search local database for an exact student barcode, student_id, or roll_number."""
    val = (barcode_value or "").strip()
    if not val:
        return None
    with session_scope() as session:
        return session.scalar(
            select(Student)
            .options(
                joinedload(Student.course),
                joinedload(Student.department),
                joinedload(Student.semester),
                joinedload(Student.academic_year),
                joinedload(Student.membership),
            )
            .where(Student.barcode == val)
        )


def get_student_detail(student_pk: int) -> Optional[Student]:
    with session_scope() as session:
        return session.scalar(
            select(Student)
            .options(
                joinedload(Student.course),
                joinedload(Student.department),
                joinedload(Student.semester),
                joinedload(Student.academic_year),
                joinedload(Student.membership),
            )
            .where(Student.id == student_pk)
        )


def search_students(
    query: str = "",
    course_id: Optional[int] = None,
    semester_id: Optional[int] = None,
    academic_year_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 500,
) -> List[Student]:
    with session_scope() as session:
        stmt = (
            select(Student)
            .options(
                joinedload(Student.course),
                joinedload(Student.semester),
                joinedload(Student.academic_year),
                joinedload(Student.membership),
            )
            .order_by(Student.full_name)
        )
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    Student.full_name.ilike(like),
                    Student.student_id.ilike(like),
                    Student.roll_number.ilike(like),
                    Student.barcode.ilike(like),
                    Student.email.ilike(like),
                )
            )
        if course_id:
            stmt = stmt.where(Student.course_id == course_id)
        if semester_id:
            stmt = stmt.where(Student.semester_id == semester_id)
        if academic_year_id:
            stmt = stmt.where(Student.academic_year_id == academic_year_id)
        if status and status != "All":
            stmt = stmt.where(Student.membership_status == status)
        return list(session.scalars(stmt.limit(limit)).unique().all())


def _store_student_photo(source_path: Optional[str], student_id_code: str) -> Optional[str]:
    if not source_path:
        return None
    src = Path(source_path)
    if not src.exists():
        return None
    photos_dir = get_app_data_dir() / "photos"
    photos_dir.mkdir(parents=True, exist_ok=True)
    # If already inside photos_dir, keep it
    if src.parent.resolve() == photos_dir.resolve():
        return str(src)
    ext = src.suffix.lower() or ".png"
    dest = photos_dir / f"{student_id_code}{ext}"
    shutil.copy2(src, dest)
    return str(dest)


def create_student(
    actor: Optional[UserSession],
    *,
    student_id: str,
    roll_number: str,
    full_name: str,
    course_id: int,
    semester_id: Optional[int],
    academic_year_id: Optional[int],
    membership_id: int,
    admission_year: int | str,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    address: Optional[str] = None,
    barcode_value: Optional[str] = None,
    photo_path: Optional[str] = None,
    membership_status: str = "Active",
) -> Student:
    sid = require_non_empty(student_id, "Student ID").upper()
    roll = require_non_empty(roll_number, "Roll Number").upper()
    name = require_non_empty(full_name, "Full Name")
    adm_yr = parse_positive_int(admission_year, "Admission Year")
    cleaned_email = validate_email(email, required=False)
    cleaned_phone = validate_phone(phone, required=False)

    with session_scope() as session:
        if session.scalar(select(Student).where(Student.student_id == sid)):
            raise ValueError(f"Student ID '{sid}' already exists.")
        if session.scalar(select(Student).where(Student.roll_number == roll)):
            raise ValueError(f"Roll Number '{roll}' already exists.")

        course = session.get(Course, course_id)
        if not course:
            raise ValueError("Selected course not found.")

        if barcode_value and barcode_value.strip():
            bc = validate_barcode(barcode_value, "Student Barcode")
            if is_barcode_in_use(bc, session=session):
                raise ValueError(f"Barcode '{bc}' is already assigned to another member or book copy.")
        else:
            prefix = get_setting("barcode_prefix_student", "LPS")
            bc = generate_unique_barcode(prefix, session=session)

        stored_photo = _store_student_photo(photo_path, sid)
        student = Student(
            student_id=sid,
            roll_number=roll,
            full_name=name,
            course_id=course.id,
            department_id=course.department_id,
            semester_id=semester_id,
            academic_year_id=academic_year_id,
            membership_id=membership_id,
            admission_year=adm_yr,
            email=cleaned_email,
            phone=cleaned_phone,
            address=(address or "").strip() or None,
            photo_path=stored_photo,
            barcode=bc,
            membership_status=membership_status or "Active",
            joined_on=date.today(),
        )
        session.add(student)
        session.flush()
        log_audit(session, actor, "STUDENT_CREATED", "Student", student.id, {"student_id": sid, "barcode": bc})
        return get_student_detail_in_session(session, student.id)


def get_student_detail_in_session(session, pk: int) -> Student:
    return session.scalar(
        select(Student)
        .options(
            joinedload(Student.course),
            joinedload(Student.department),
            joinedload(Student.semester),
            joinedload(Student.academic_year),
            joinedload(Student.membership),
        )
        .where(Student.id == pk)
    )


def update_student(
    actor: Optional[UserSession],
    student_pk: int,
    *,
    student_id: str,
    roll_number: str,
    full_name: str,
    course_id: int,
    semester_id: Optional[int],
    academic_year_id: Optional[int],
    membership_id: int,
    admission_year: int | str,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    address: Optional[str] = None,
    barcode_value: Optional[str] = None,
    photo_path: Optional[str] = None,
    membership_status: str = "Active",
) -> Student:
    sid = require_non_empty(student_id, "Student ID").upper()
    roll = require_non_empty(roll_number, "Roll Number").upper()
    name = require_non_empty(full_name, "Full Name")
    adm_yr = parse_positive_int(admission_year, "Admission Year")
    cleaned_email = validate_email(email, required=False)
    cleaned_phone = validate_phone(phone, required=False)

    with session_scope() as session:
        student = session.get(Student, student_pk)
        if not student:
            raise ValueError("Student record not found.")

        dup_sid = session.scalar(select(Student).where(Student.student_id == sid, Student.id != student_pk))
        if dup_sid:
            raise ValueError(f"Student ID '{sid}' is already assigned to another student.")
        dup_roll = session.scalar(select(Student).where(Student.roll_number == roll, Student.id != student_pk))
        if dup_roll:
            raise ValueError(f"Roll Number '{roll}' is already assigned to another student.")

        if barcode_value and barcode_value.strip():
            bc = validate_barcode(barcode_value, "Student Barcode")
            if bc != student.barcode and is_barcode_in_use(bc, session=session):
                raise ValueError(f"Barcode '{bc}' is already assigned to another member or book copy.")
            student.barcode = bc

        course = session.get(Course, course_id)
        if not course:
            raise ValueError("Selected course not found.")

        student.student_id = sid
        student.roll_number = roll
        student.full_name = name
        student.course_id = course.id
        student.department_id = course.department_id
        student.semester_id = semester_id
        student.academic_year_id = academic_year_id
        student.membership_id = membership_id
        student.admission_year = adm_yr
        student.email = cleaned_email
        student.phone = cleaned_phone
        student.address = (address or "").strip() or None
        student.membership_status = membership_status
        if photo_path:
            student.photo_path = _store_student_photo(photo_path, sid)

        log_audit(session, actor, "STUDENT_UPDATED", "Student", student.id, {"student_id": sid, "status": membership_status})
        return get_student_detail_in_session(session, student.id)


def assign_student_barcode(actor: Optional[UserSession], student_pk: int, barcode_value: str) -> Student:
    bc = validate_barcode(barcode_value, "Student Barcode")
    with session_scope() as session:
        student = session.get(Student, student_pk)
        if not student:
            raise ValueError("Student record not found.")
        if bc != student.barcode and is_barcode_in_use(bc, session=session):
            raise ValueError(f"Barcode '{bc}' is already assigned to another record.")
        student.barcode = bc
        log_audit(session, actor, "STUDENT_BARCODE_ASSIGNED", "Student", student.id, {"barcode": bc})
        return get_student_detail_in_session(session, student.id)


def deactivate_student(actor: Optional[UserSession], student_pk: int) -> None:
    with session_scope() as session:
        student = session.get(Student, student_pk)
        if not student:
            raise ValueError("Student not found.")
        student.membership_status = "Deactivated"
        log_audit(session, actor, "STUDENT_DEACTIVATED", "Student", student.id, {"student_id": student.student_id})


def delete_student_safely(actor: Optional[UserSession], student_pk: int) -> None:
    """
    Prevent deleting a student who has active issues or any transaction/fine history.
    """
    with session_scope() as session:
        student = session.get(Student, student_pk)
        if not student:
            raise ValueError("Student not found.")

        active_issues = session.scalar(
            select(func.count(IssueTransaction.id)).where(
                IssueTransaction.student_id == student_pk,
                IssueTransaction.status.in_(["Issued", "Overdue"]),
            )
        )
        if active_issues and active_issues > 0:
            raise ValueError("Cannot delete student with active issued books. Return all books first.")

        any_history = session.scalar(
            select(func.count(IssueTransaction.id)).where(IssueTransaction.student_id == student_pk)
        )
        any_fines = session.scalar(
            select(func.count(FineTransaction.id)).where(FineTransaction.student_id == student_pk)
        )
        if (any_history and any_history > 0) or (any_fines and any_fines > 0):
            raise ValueError(
                "Student has historical borrowing/fine records. Deactivate membership instead of deleting."
            )

        sid = student.student_id
        session.delete(student)
        log_audit(session, actor, "STUDENT_DELETED", "Student", student_pk, {"student_id": sid})


def import_students_from_excel(actor: Optional[UserSession], file_path: str | Path) -> Tuple[int, List[str]]:
    """
    Import students from Excel. Expected columns:
    student_id, roll_number, full_name, course_code, semester_number (opt), academic_year (opt),
    admission_year, email (opt), phone (opt), barcode (opt)
    Returns (imported_count, error_messages).
    """
    rows = read_excel_rows(file_path)
    if not rows:
        raise ValueError("Excel file has no data rows.")

    with session_scope() as session:
        courses_by_code = {c.code.upper(): c for c in session.scalars(select(Course)).all()}
        years_by_label = {y.year_label: y for y in session.scalars(select(AcademicYear)).all()}
        default_year = session.scalar(select(AcademicYear).where(AcademicYear.is_current == True))
        default_membership = session.scalar(select(Membership).order_by(Membership.id))
        sems_map = {(s.course_id, s.semester_number): s for s in session.scalars(select(Semester)).all()}

    imported = 0
    errors: List[str] = []
    for idx, row in enumerate(rows, start=2):
        try:
            ccode = str(row.get("course_code") or row.get("course") or "").strip().upper()
            course = courses_by_code.get(ccode)
            if not course:
                raise ValueError(f"Unknown course '{ccode}'")

            sem_num_raw = row.get("semester_number") or row.get("semester")
            sem_id = None
            if sem_num_raw:
                try:
                    sem_num = int(str(sem_num_raw).strip())
                    if (course.id, sem_num) in sems_map:
                        sem_id = sems_map[(course.id, sem_num)].id
                except Exception:
                    pass

            ay_label = str(row.get("academic_year") or "").strip()
            ay_id = years_by_label[ay_label].id if ay_label in years_by_label else (default_year.id if default_year else None)

            create_student(
                actor,
                student_id=str(row.get("student_id") or ""),
                roll_number=str(row.get("roll_number") or row.get("roll_no") or ""),
                full_name=str(row.get("full_name") or row.get("name") or ""),
                course_id=course.id,
                semester_id=sem_id,
                academic_year_id=ay_id,
                membership_id=default_membership.id if default_membership else 1,
                admission_year=row.get("admission_year") or date.today().year,
                email=str(row.get("email") or ""),
                phone=str(row.get("phone") or ""),
                address=str(row.get("address") or ""),
                barcode_value=str(row.get("barcode") or ""),
            )
            imported += 1
        except Exception as exc:
            errors.append(f"Row {idx}: {exc}")

    return imported, errors


def export_students_to_excel(output_path: str | Path, students: List[Student]) -> Path:
    college_name = get_setting("college_name", "LibraryPro")
    cols = [
        "Student ID",
        "Roll Number",
        "Full Name",
        "Course",
        "Semester",
        "Academic Year",
        "Membership",
        "Admission Year",
        "Email",
        "Phone",
        "Barcode",
        "Status",
        "Joined On",
    ]
    rows = [
        [
            s.student_id,
            s.roll_number,
            s.full_name,
            s.course.code if s.course else "—",
            s.semester.name if s.semester else "—",
            s.academic_year.year_label if s.academic_year else "—",
            s.membership.name if s.membership else "—",
            s.admission_year,
            s.email or "",
            s.phone or "",
            s.barcode,
            s.membership_status,
            s.joined_on.isoformat(),
        ]
        for s in students
    ]
    return export_tabular_excel(
        output_path,
        sheet_name="Students",
        college_name=college_name,
        report_title="Student & Member Directory",
        columns=cols,
        rows=rows,
    )
