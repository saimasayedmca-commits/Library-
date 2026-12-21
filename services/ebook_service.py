"""
Local E-Book Catalog management service (optional module, strictly local files).
"""
from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import joinedload

from config import get_app_data_dir
from database.connection import session_scope
from database.models import EBook, EBookAccessLog
from services.auth_service import log_audit
from utils.security import UserSession
from utils.validators import require_non_empty


def list_ebooks(query: str = "", course_id: Optional[int] = None, category_id: Optional[int] = None) -> List[EBook]:
    with session_scope() as session:
        stmt = (
            select(EBook)
            .options(joinedload(EBook.category), joinedload(EBook.course_collection))
            .order_by(desc(EBook.created_at))
        )
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            stmt = stmt.where(or_(EBook.title.ilike(like), EBook.author.ilike(like), EBook.isbn.ilike(like)))
        if course_id:
            stmt = stmt.where(EBook.course_collection_id == course_id)
        if category_id:
            stmt = stmt.where(EBook.category_id == category_id)
        return list(session.scalars(stmt).unique().all())


def add_ebook(
    actor: Optional[UserSession],
    *,
    title: str,
    author: str,
    source_file_path: str,
    isbn: str = "",
    category_id: Optional[int] = None,
    course_collection_id: Optional[int] = None,
    access_policy_code: str = "ALL_COURSES",
) -> EBook:
    t = require_non_empty(title, "E-Book Title")
    a = require_non_empty(author, "Author")
    src = Path(require_non_empty(source_file_path, "E-Book File"))
    if not src.exists():
        raise ValueError(f"E-Book file does not exist: {src}")

    ebooks_dir = get_app_data_dir() / "ebooks"
    ebooks_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{src.name}"
    dest = ebooks_dir / safe_name
    shutil.copy2(src, dest)

    with session_scope() as session:
        eb = EBook(
            title=t,
            author=a,
            isbn=isbn.strip() or None,
            category_id=category_id,
            course_collection_id=course_collection_id,
            access_policy_code=access_policy_code or "ALL_COURSES",
            file_path=str(dest),
            file_format=src.suffix.lstrip(".").upper() or "PDF",
            file_size_bytes=dest.stat().st_size,
            access_count=0,
        )
        session.add(eb)
        session.flush()
        log_audit(session, actor, "EBOOK_ADDED", "EBook", eb.id, {"title": t})
        return eb


def record_ebook_access(actor: Optional[UserSession], ebook_id: int) -> str:
    with session_scope() as session:
        eb = session.get(EBook, ebook_id)
        if not eb:
            raise ValueError("E-Book not found.")
        if not Path(eb.file_path).exists():
            raise ValueError(f"Local e-book file missing: {eb.file_path}")
        eb.access_count += 1
        eb.last_accessed_at = datetime.now(timezone.utc)
        session.add(
            EBookAccessLog(
                ebook_id=eb.id,
                accessed_by_user_id=actor.user_id if actor else None,
            )
        )
        return eb.file_path
