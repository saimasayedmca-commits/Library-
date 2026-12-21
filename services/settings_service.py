"""
Application settings and Academic Year management service.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select

from database.connection import session_scope
from database.models import AcademicYear, ApplicationSetting
from services.auth_service import log_audit
from utils.security import UserSession
from utils.validators import parse_date_flexible, require_non_empty


def get_all_settings() -> Dict[str, str]:
    with session_scope() as session:
        rows = session.scalars(select(ApplicationSetting)).all()
        return {r.setting_key: r.setting_value for r in rows}


def get_setting(key: str, default: str = "") -> str:
    with session_scope() as session:
        row = session.scalar(select(ApplicationSetting).where(ApplicationSetting.setting_key == key))
        return row.setting_value if row else default


def get_bool_setting(key: str, default: bool = False) -> bool:
    val = get_setting(key, "true" if default else "false").strip().lower()
    return val in ("1", "true", "yes", "on")


def get_int_setting(key: str, default: int = 0) -> int:
    try:
        return int(get_setting(key, str(default)))
    except Exception:
        return default


def get_decimal_setting(key: str, default: str = "0.00") -> Decimal:
    try:
        return Decimal(get_setting(key, default))
    except Exception:
        return Decimal(default)


def update_settings(actor: Optional[UserSession], updates: Dict[str, Any]) -> None:
    with session_scope() as session:
        for key, val in updates.items():
            str_val = "true" if val is True else ("false" if val is False else str(val))
            row = session.scalar(select(ApplicationSetting).where(ApplicationSetting.setting_key == key))
            if row:
                row.setting_value = str_val
                row.updated_at = datetime.now(timezone.utc)
            else:
                session.add(ApplicationSetting(setting_key=key, setting_value=str_val))
        log_audit(session, actor, "SETTINGS_UPDATED", "ApplicationSetting", None, {"keys": list(updates.keys())})


def list_academic_years() -> List[AcademicYear]:
    with session_scope() as session:
        return list(session.scalars(select(AcademicYear).order_by(desc(AcademicYear.year_label))).all())


def get_current_academic_year() -> Optional[AcademicYear]:
    with session_scope() as session:
        return session.scalar(select(AcademicYear).where(AcademicYear.is_current == True))


def create_academic_year(
    actor: UserSession,
    year_label: str,
    start_date_val: date | str,
    end_date_val: date | str,
    is_current: bool = False,
) -> AcademicYear:
    label = require_non_empty(year_label, "Academic Year Label")
    sdate = parse_date_flexible(start_date_val, "Start Date")
    edate = parse_date_flexible(end_date_val, "End Date")
    if edate <= sdate:
        raise ValueError("End date must be after start date.")

    with session_scope() as session:
        if session.scalar(select(AcademicYear).where(AcademicYear.year_label == label)):
            raise ValueError(f"Academic year '{label}' already exists.")
        if is_current:
            for existing in session.scalars(select(AcademicYear).where(AcademicYear.is_current == True)):
                existing.is_current = False
        ay = AcademicYear(
            year_label=label,
            start_date=sdate,
            end_date=edate,
            is_current=is_current,
            is_active=True,
        )
        session.add(ay)
        session.flush()
        log_audit(session, actor, "ACADEMIC_YEAR_CREATED", "AcademicYear", ay.id, {"year_label": label})
        return ay


def set_current_academic_year(actor: UserSession, academic_year_id: int) -> None:
    with session_scope() as session:
        target = session.get(AcademicYear, academic_year_id)
        if not target:
            raise ValueError("Academic year not found.")
        for ay in session.scalars(select(AcademicYear)):
            ay.is_current = ay.id == academic_year_id
        log_audit(session, actor, "ACADEMIC_YEAR_SET_CURRENT", "AcademicYear", target.id, {"year_label": target.year_label})
