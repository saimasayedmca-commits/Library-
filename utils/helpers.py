"""
General formatting, logging, and ID-generation helpers for LibraryPro.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, date
from decimal import Decimal
from logging.handlers import RotatingFileHandler
from typing import Optional

from config import get_app_data_dir


def get_logger(name: str = "LibraryPro") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    log_file = get_app_data_dir() / "logs" / "librarypro.log"
    handler = RotatingFileHandler(log_file, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8")
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return logger


def generate_code(prefix: str) -> str:
    """Generate a unique human-readable reference code (e.g. ISS-20261125-A1B2C3)."""
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    suffix = secrets.token_hex(3).upper()
    return f"{prefix}-{stamp}-{suffix}"


def format_currency(amount: Decimal | float | int, symbol: str = "₹") -> str:
    val = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    return f"{symbol}{val:,.2f}"


def format_date(d: Optional[date | datetime]) -> str:
    if d is None:
        return "—"
    if isinstance(d, datetime):
        return d.strftime("%d %b %Y, %I:%M %p")
    return d.strftime("%d %b %Y")
