"""
Input validation helpers for LibraryPro.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^[0-9+\-\s()]{7,20}$")
BARCODE_RE = re.compile(r"^[A-Za-z0-9\-_./]{3,64}$")
CODE_RE = re.compile(r"^[A-Za-z0-9\-_]{2,24}$")


def require_non_empty(value: Optional[str], field_name: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError(f"{field_name} is required.")
    return cleaned


def validate_email(email: Optional[str], required: bool = False) -> Optional[str]:
    cleaned = (email or "").strip()
    if not cleaned:
        if required:
            raise ValueError("Email address is required.")
        return None
    if not EMAIL_RE.match(cleaned):
        raise ValueError(f"Invalid email address: '{cleaned}'")
    return cleaned


def validate_phone(phone: Optional[str], required: bool = False) -> Optional[str]:
    cleaned = (phone or "").strip()
    if not cleaned:
        if required:
            raise ValueError("Phone number is required.")
        return None
    if not PHONE_RE.match(cleaned):
        raise ValueError(f"Invalid phone number: '{cleaned}'")
    return cleaned


def validate_barcode(barcode: Optional[str], field_name: str = "Barcode") -> str:
    cleaned = require_non_empty(barcode, field_name)
    if not BARCODE_RE.match(cleaned):
        raise ValueError(
            f"{field_name} must be 3-64 characters using letters, numbers, or - _ . /"
        )
    return cleaned


def validate_code(code: Optional[str], field_name: str = "Code") -> str:
    cleaned = require_non_empty(code, field_name).upper()
    if not CODE_RE.match(cleaned):
        raise ValueError(f"{field_name} must be 2-24 alphanumeric characters (- or _ allowed).")
    return cleaned


def parse_positive_int(value: str | int, field_name: str, allow_zero: bool = False) -> int:
    try:
        num = int(str(value).strip())
    except Exception:
        raise ValueError(f"{field_name} must be a whole number.")
    if allow_zero:
        if num < 0:
            raise ValueError(f"{field_name} cannot be negative.")
    else:
        if num <= 0:
            raise ValueError(f"{field_name} must be greater than zero.")
    return num


def parse_decimal(value: str | int | float | Decimal, field_name: str, allow_zero: bool = True) -> Decimal:
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field_name} must be a valid number.")
    if allow_zero:
        if dec < Decimal("0"):
            raise ValueError(f"{field_name} cannot be negative.")
    else:
        if dec <= Decimal("0"):
            raise ValueError(f"{field_name} must be greater than zero.")
    return dec.quantize(Decimal("0.01"))


def parse_date_flexible(value: str | date | datetime, field_name: str = "Date") -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = require_non_empty(str(value), field_name)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"{field_name} must be in YYYY-MM-DD format (got '{raw}').")
