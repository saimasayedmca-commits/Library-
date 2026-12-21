"""
Course, Department, Semester, and Course-Wise Borrowing Rule management service.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from database.connection import session_scope
from database.models import (
    BookTitle,
    Course,
    Department,
    IssueTransaction,
    Semester,
    Student,
)
from services.auth_service import log_audit
from utils.security import UserSession
from utils.validators import parse_decimal, parse_positive_int, require_non_empty, validate_code


def list_departments(active_only: bool = False) -> List[Department]:
    with session_scope() as session:
        stmt = select(Department).order_by(Department.name)
        if active_only:
            stmt = stmt.where(Department.is_active == True)
        return list(session.scalars(stmt).all())


def create_department(actor: Optional[UserSession], code: str, name: str, description: str = "") -> Department:
    c = validate_code(code, "Department Code")
    n = require_non_empty(name, "Department Name")
    with session_scope() as session:
        if session.scalar(select(Department).where((Department.code == c) | (Department.name == n))):
            raise ValueError("Department code or name already exists.")
        dept = Department(code=c, name=n, description=description.strip() or None, is_active=True)
        session.add(dept)
        session.flush()
        log_audit(session, actor, "DEPARTMENT_CREATED", "Department", dept.id, {"code": c, "name": n})
        return dept


def update_department(actor: Optional[UserSession], dept_id: int, name: str, description: str = "", is_active: bool = True) -> Department:
    n = require_non_empty(name, "Department Name")
    with session_scope() as session:
        dept = session.get(Department, dept_id)
        if not dept:
            raise ValueError("Department not found.")
        dept.name = n
        dept.description = description.strip() or None
        dept.is_active = is_active
        log_audit(session, actor, "DEPARTMENT_UPDATED", "Department", dept.id, {"name": n, "is_active": is_active})
        return dept


def list_courses(active_only: bool = False) -> List[Course]:
    with session_scope() as session:
        stmt = (
            select(Course)
            .options(joinedload(Course.department), joinedload(Course.semesters))
            .order_by(Course.code)
        )
        if active_only:
            stmt = stmt.where(Course.is_active == True)
        return list(session.scalars(stmt).unique().all())


def get_course(course_id: int) -> Optional[Course]:
    with session_scope() as session:
        return session.scalar(
            select(Course)
            .options(joinedload(Course.department), joinedload(Course.semesters))
            .where(Course.id == course_id)
        )


def list_semesters(course_id: int) -> List[Semester]:
    with session_scope() as session:
        return list(
            session.scalars(
                select(Semester).where(Semester.course_id == course_id).order_by(Semester.semester_number)
            ).all()
        )


def create_course(
    actor: Optional[UserSession],
    *,
    code: str,
    name: str,
    department_id: Optional[int],
    duration_years: int | str = 3,
    total_semesters: int | str = 6,
    max_books_allowed: int | str = 3,
    loan_period_days: int | str = 14,
    max_renewals: int | str = 1,
    fine_per_day: Decimal | str = "2.00",
    reservation_limit: int | str = 2,
    semester_names: Optional[List[str]] = None,
) -> Course:
    c = validate_code(code, "Course Code")
    n = require_non_empty(name, "Course Name")
    dur = parse_positive_int(duration_years, "Duration (Years)")
    sems = parse_positive_int(total_semesters, "Total Semesters")
    max_b = parse_positive_int(max_books_allowed, "Max Books Allowed")
    days = parse_positive_int(loan_period_days, "Loan Period (Days)")
    ren = parse_positive_int(max_renewals, "Max Renewals", allow_zero=True)
    fine = parse_decimal(fine_per_day, "Fine Per Day", allow_zero=True)
    res_lim = parse_positive_int(reservation_limit, "Reservation Limit", allow_zero=True)

    with session_scope() as session:
        if session.scalar(select(Course).where(Course.code == c)):
            raise ValueError(f"Course code '{c}' already exists.")
        course = Course(
            code=c,
            name=n,
            department_id=department_id,
            duration_years=dur,
            total_semesters=sems,
            max_books_allowed=max_b,
            loan_period_days=days,
            max_renewals=ren,
            fine_per_day=fine,
            reservation_limit=res_lim,
            is_active=True,
        )
        session.add(course)
        session.flush()
        for idx in range(1, sems + 1):
            sname = (
                semester_names[idx - 1].strip()
                if semester_names and idx <= len(semester_names) and semester_names[idx - 1].strip()
                else f"Semester {idx}"
            )
            session.add(Semester(course_id=course.id, semester_number=idx, name=sname, is_active=True))
        log_audit(session, actor, "COURSE_CREATED", "Course", course.id, {"code": c, "name": n})
        return course


def update_course(
    actor: Optional[UserSession],
    course_id: int,
    *,
    name: str,
    department_id: Optional[int],
    duration_years: int | str,
    total_semesters: int | str,
    max_books_allowed: int | str,
    loan_period_days: int | str,
    max_renewals: int | str,
    fine_per_day: Decimal | str,
    reservation_limit: int | str,
    is_active: bool,
) -> Course:
    n = require_non_empty(name, "Course Name")
    dur = parse_positive_int(duration_years, "Duration (Years)")
    sems = parse_positive_int(total_semesters, "Total Semesters")
    max_b = parse_positive_int(max_books_allowed, "Max Books Allowed")
    days = parse_positive_int(loan_period_days, "Loan Period (Days)")
    ren = parse_positive_int(max_renewals, "Max Renewals", allow_zero=True)
    fine = parse_decimal(fine_per_day, "Fine Per Day", allow_zero=True)
    res_lim = parse_positive_int(reservation_limit, "Reservation Limit", allow_zero=True)

    with session_scope() as session:
        course = session.scalar(
            select(Course).options(joinedload(Course.semesters)).where(Course.id == course_id)
        )
        if not course:
            raise ValueError("Course not found.")
        course.name = n
        course.department_id = department_id
        course.duration_years = dur
        course.total_semesters = sems
        course.max_books_allowed = max_b
        course.loan_period_days = days
        course.max_renewals = ren
        course.fine_per_day = fine
        course.reservation_limit = res_lim
        course.is_active = is_active

        existing_nums = {s.semester_number: s for s in course.semesters}
        for num in range(1, sems + 1):
            if num not in existing_nums:
                session.add(Semester(course_id=course.id, semester_number=num, name=f"Semester {num}", is_active=True))
            else:
                existing_nums[num].is_active = True
        for num, sem_obj in existing_nums.items():
            if num > sems:
                sem_obj.is_active = False

        log_audit(session, actor, "COURSE_UPDATED", "Course", course.id, {"code": course.code, "is_active": is_active})
        return course


def toggle_course_active(actor: Optional[UserSession], course_id: int, active: bool) -> None:
    with session_scope() as session:
        course = session.get(Course, course_id)
        if not course:
            raise ValueError("Course not found.")
        course.is_active = active
        log_audit(session, actor, "COURSE_STATUS_CHANGED", "Course", course.id, {"is_active": active})


def get_course_statistics() -> List[Dict]:
    """Compute real database statistics per course: student count, collection titles, active issues."""
    with session_scope() as session:
        courses = session.scalars(select(Course).options(joinedload(Course.department)).order_by(Course.code)).all()
        results: List[Dict] = []
        for c in courses:
            student_count = session.scalar(
                select(func.count(Student.id)).where(Student.course_id == c.id, Student.membership_status == "Active")
            ) or 0
            total_students = session.scalar(select(func.count(Student.id)).where(Student.course_id == c.id)) or 0
            collection_titles = session.scalar(
                select(func.count(BookTitle.id)).where(BookTitle.course_collection_id == c.id)
            ) or 0
            active_issues = session.scalar(
                select(func.count(IssueTransaction.id))
                .join(Student, IssueTransaction.student_id == Student.id)
                .where(Student.course_id == c.id, IssueTransaction.status.in_(["Issued", "Overdue"]))
            ) or 0
            total_issues = session.scalar(
                select(func.count(IssueTransaction.id))
                .join(Student, IssueTransaction.student_id == Student.id)
                .where(Student.course_id == c.id)
            ) or 0
            results.append(
                {
                    "course_id": c.id,
                    "code": c.code,
                    "name": c.name,
                    "department": c.department.name if c.department else "—",
                    "is_active": c.is_active,
                    "active_students": int(student_count),
                    "total_students": int(total_students),
                    "collection_titles": int(collection_titles),
                    "active_issues": int(active_issues),
                    "total_issues": int(total_issues),
                    "max_books_allowed": c.max_books_allowed,
                    "loan_period_days": c.loan_period_days,
                    "fine_per_day": c.fine_per_day,
                }
            )
        return results
