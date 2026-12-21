"""
Book Title & Physical Book Copy catalog management service.
Enforces strict separation between titles and physical copies, unique barcodes/accession numbers,
and course access policy resolution.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from database.connection import session_scope
from database.models import (
    Author,
    BookAccessPolicy,
    BookCopy,
    BookTitle,
    Category,
    Course,
    IssueTransaction,
    Publisher,
    Student,
    Supplier,
)
from services.auth_service import log_audit
from services.barcode_service import generate_unique_barcode, is_barcode_in_use
from services.settings_service import get_setting
from utils.excel_export import export_tabular_excel, read_excel_rows
from utils.security import UserSession
from utils.validators import parse_date_flexible, parse_decimal, parse_positive_int, require_non_empty, validate_barcode


def list_categories() -> List[Category]:
    with session_scope() as session:
        return list(session.scalars(select(Category).order_by(Category.name)).all())


def create_category(actor: Optional[UserSession], name: str, color_hex: str = "#10B981", description: str = "") -> Category:
    n = require_non_empty(name, "Category Name")
    with session_scope() as session:
        if session.scalar(select(Category).where(Category.name == n)):
            raise ValueError(f"Category '{n}' already exists.")
        cat = Category(name=n, color_hex=color_hex, description=description.strip() or None)
        session.add(cat)
        session.flush()
        log_audit(session, actor, "CATEGORY_CREATED", "Category", cat.id, {"name": n})
        return cat


def list_access_policies() -> List[BookAccessPolicy]:
    with session_scope() as session:
        return list(session.scalars(select(BookAccessPolicy)).all())


def _get_or_create_author(session, author_name: str) -> Author:
    cleaned = require_non_empty(author_name, "Author")
    existing = session.scalar(select(Author).where(func.lower(Author.name) == cleaned.lower()))
    if existing:
        return existing
    author = Author(name=cleaned)
    session.add(author)
    session.flush()
    return author


def _get_or_create_publisher(session, publisher_name: Optional[str]) -> Optional[Publisher]:
    cleaned = (publisher_name or "").strip()
    if not cleaned:
        return None
    existing = session.scalar(select(Publisher).where(func.lower(Publisher.name) == cleaned.lower()))
    if existing:
        return existing
    pub = Publisher(name=cleaned)
    session.add(pub)
    session.flush()
    return pub


def create_book_title_with_copies(
    actor: Optional[UserSession],
    *,
    title: str,
    author_name: str,
    category_id: int,
    isbn: Optional[str] = None,
    subtitle: Optional[str] = None,
    co_author: Optional[str] = None,
    publisher_name: Optional[str] = None,
    edition: Optional[str] = None,
    publication_year: Optional[int | str] = None,
    subject: Optional[str] = None,
    language: str = "English",
    course_collection_id: Optional[int] = None,
    access_policy_code: str = "ALL_COURSES",
    allowed_course_ids: Optional[List[int]] = None,
    description: Optional[str] = None,
    # Initial copy details:
    num_copies: int | str = 1,
    accession_prefix: str = "ACC",
    explicit_accession_number: Optional[str] = None,
    explicit_barcode: Optional[str] = None,
    shelf_number: Optional[str] = None,
    rack_number: Optional[str] = None,
    price: Decimal | str = "0.00",
    purchase_date: Optional[date | str] = None,
    supplier_id: Optional[int] = None,
    book_condition: str = "Good",
) -> Tuple[BookTitle, List[BookCopy]]:
    t = require_non_empty(title, "Book Title")
    copies_count = parse_positive_int(num_copies, "Number of Copies")
    if copies_count > 1 and (explicit_barcode or explicit_accession_number):
        raise ValueError("Explicit single barcode or accession number can only be specified when adding 1 copy.")

    pub_yr = parse_positive_int(publication_year, "Publication Year") if str(publication_year or "").strip() else None
    unit_price = parse_decimal(price or "0.00", "Book Price", allow_zero=True)
    pdate = parse_date_flexible(purchase_date, "Purchase Date") if str(purchase_date or "").strip() else None

    with session_scope() as session:
        author = _get_or_create_author(session, author_name)
        publisher = _get_or_create_publisher(session, publisher_name)

        bt = BookTitle(
            isbn=(isbn or "").strip() or None,
            title=t,
            subtitle=(subtitle or "").strip() or None,
            author_id=author.id,
            co_author=(co_author or "").strip() or None,
            publisher_id=publisher.id if publisher else None,
            edition=(edition or "").strip() or None,
            publication_year=pub_yr,
            subject=(subject or "").strip() or None,
            category_id=category_id,
            language=(language or "English").strip(),
            course_collection_id=course_collection_id,
            access_policy_code=access_policy_code,
            description=(description or "").strip() or None,
        )
        if access_policy_code == "SELECTED_COURSES" and allowed_course_ids:
            bt.allowed_courses = list(
                session.scalars(select(Course).where(Course.id.in_(allowed_course_ids))).all()
            )
        session.add(bt)
        session.flush()

        created_copies = _add_copies_in_session(
            session,
            bt.id,
            count=copies_count,
            accession_prefix=accession_prefix,
            explicit_accession_number=explicit_accession_number,
            explicit_barcode=explicit_barcode,
            shelf_number=shelf_number,
            rack_number=rack_number,
            price=unit_price,
            purchase_date=pdate,
            supplier_id=supplier_id,
            book_condition=book_condition,
        )
        log_audit(
            session,
            actor,
            "BOOK_CREATED",
            "BookTitle",
            bt.id,
            {"title": t, "copies_added": len(created_copies)},
        )
        return get_book_title_detail_in_session(session, bt.id), created_copies


def _next_accession_number(session, prefix: str = "ACC") -> str:
    clean = (prefix or "ACC").strip().upper()
    total = session.scalar(select(func.count(BookCopy.id))) or 0
    seq = int(total) + 1
    while True:
        candidate = f"{clean}-{seq:06d}"
        if not session.scalar(select(BookCopy.id).where(BookCopy.accession_number == candidate)):
            return candidate
        seq += 1


def _add_copies_in_session(
    session,
    book_title_id: int,
    *,
    count: int = 1,
    accession_prefix: str = "ACC",
    explicit_accession_number: Optional[str] = None,
    explicit_barcode: Optional[str] = None,
    shelf_number: Optional[str] = None,
    rack_number: Optional[str] = None,
    price: Decimal = Decimal("0.00"),
    purchase_date: Optional[date] = None,
    supplier_id: Optional[int] = None,
    purchase_id: Optional[int] = None,
    book_condition: str = "Good",
) -> List[BookCopy]:
    created: List[BookCopy] = []
    bc_prefix = get_setting("barcode_prefix_book", "LPB")
    for idx in range(count):
        if idx == 0 and explicit_accession_number and explicit_accession_number.strip():
            acc_no = explicit_accession_number.strip().upper()
            if session.scalar(select(BookCopy.id).where(BookCopy.accession_number == acc_no)):
                raise ValueError(f"Accession number '{acc_no}' already exists.")
        else:
            acc_no = _next_accession_number(session, accession_prefix)

        if idx == 0 and explicit_barcode and explicit_barcode.strip():
            bc_val = validate_barcode(explicit_barcode, "Book Barcode")
            if is_barcode_in_use(bc_val, session=session):
                raise ValueError(f"Barcode '{bc_val}' is already assigned to another record.")
        else:
            bc_val = generate_unique_barcode(bc_prefix, session=session)

        copy = BookCopy(
            book_title_id=book_title_id,
            accession_number=acc_no,
            barcode=bc_val,
            shelf_number=(shelf_number or "").strip() or None,
            rack_number=(rack_number or "").strip() or None,
            price=price,
            purchase_date=purchase_date,
            supplier_id=supplier_id,
            purchase_id=purchase_id,
            book_condition=book_condition or "Good",
            status="Available",
        )
        session.add(copy)
        session.flush()
        created.append(copy)
    return created


def add_copies_to_title(
    actor: Optional[UserSession],
    book_title_id: int,
    *,
    count: int | str = 1,
    explicit_accession_number: Optional[str] = None,
    explicit_barcode: Optional[str] = None,
    shelf_number: Optional[str] = None,
    rack_number: Optional[str] = None,
    price: Decimal | str = "0.00",
    purchase_date: Optional[date | str] = None,
    supplier_id: Optional[int] = None,
    book_condition: str = "Good",
) -> List[BookCopy]:
    cnt = parse_positive_int(count, "Number of Copies")
    if cnt > 1 and (explicit_barcode or explicit_accession_number):
        raise ValueError("Explicit barcode/accession can only be provided when adding a single copy.")
    unit_price = parse_decimal(price or "0.00", "Book Price", allow_zero=True)
    pdate = parse_date_flexible(purchase_date, "Purchase Date") if str(purchase_date or "").strip() else None

    with session_scope() as session:
        bt = session.get(BookTitle, book_title_id)
        if not bt:
            raise ValueError("Book title not found.")
        copies = _add_copies_in_session(
            session,
            book_title_id,
            count=cnt,
            explicit_accession_number=explicit_accession_number,
            explicit_barcode=explicit_barcode,
            shelf_number=shelf_number,
            rack_number=rack_number,
            price=unit_price,
            purchase_date=pdate,
            supplier_id=supplier_id,
            book_condition=book_condition,
        )
        log_audit(session, actor, "BOOK_COPIES_ADDED", "BookTitle", book_title_id, {"count": len(copies)})
        return copies


def update_book_title(
    actor: Optional[UserSession],
    book_title_id: int,
    *,
    title: str,
    author_name: str,
    category_id: int,
    isbn: Optional[str] = None,
    subtitle: Optional[str] = None,
    co_author: Optional[str] = None,
    publisher_name: Optional[str] = None,
    edition: Optional[str] = None,
    publication_year: Optional[int | str] = None,
    subject: Optional[str] = None,
    language: str = "English",
    course_collection_id: Optional[int] = None,
    access_policy_code: str = "ALL_COURSES",
    allowed_course_ids: Optional[List[int]] = None,
    description: Optional[str] = None,
) -> BookTitle:
    t = require_non_empty(title, "Book Title")
    pub_yr = parse_positive_int(publication_year, "Publication Year") if str(publication_year or "").strip() else None

    with session_scope() as session:
        bt = session.scalar(
            select(BookTitle).options(joinedload(BookTitle.allowed_courses)).where(BookTitle.id == book_title_id)
        )
        if not bt:
            raise ValueError("Book title not found.")
        author = _get_or_create_author(session, author_name)
        publisher = _get_or_create_publisher(session, publisher_name)

        bt.isbn = (isbn or "").strip() or None
        bt.title = t
        bt.subtitle = (subtitle or "").strip() or None
        bt.author_id = author.id
        bt.co_author = (co_author or "").strip() or None
        bt.publisher_id = publisher.id if publisher else None
        bt.edition = (edition or "").strip() or None
        bt.publication_year = pub_yr
        bt.subject = (subject or "").strip() or None
        bt.category_id = category_id
        bt.language = (language or "English").strip()
        bt.course_collection_id = course_collection_id
        bt.access_policy_code = access_policy_code
        bt.description = (description or "").strip() or None
        if access_policy_code == "SELECTED_COURSES" and allowed_course_ids:
            bt.allowed_courses = list(session.scalars(select(Course).where(Course.id.in_(allowed_course_ids))).all())
        else:
            bt.allowed_courses = []

        log_audit(session, actor, "BOOK_TITLE_UPDATED", "BookTitle", bt.id, {"title": t})
        return get_book_title_detail_in_session(session, bt.id)


def delete_book_title(actor: Optional[UserSession], book_title_id: int) -> str:
    """Delete a book title and its copies if no circulation history references its copies."""
    with session_scope() as session:
        bt = session.scalar(select(BookTitle).where(BookTitle.id == book_title_id))
        if not bt:
            raise ValueError("Book title not found.")

        issue_count = session.scalar(
            select(func.count(IssueTransaction.id))
            .select_from(IssueTransaction)
            .join(BookCopy, IssueTransaction.book_copy_id == BookCopy.id)
            .where(BookCopy.book_title_id == book_title_id)
        ) or 0
        if issue_count:
            raise ValueError("This title cannot be deleted because one or more copies have circulation history.")

        title = bt.title
        log_audit(session, actor, "BOOK_TITLE_DELETED", "BookTitle", bt.id, {"title": title})
        session.delete(bt)
        return title


def update_copy_status_or_barcode(
    actor: Optional[UserSession],
    copy_id: int,
    *,
    barcode_value: Optional[str] = None,
    shelf_number: Optional[str] = None,
    rack_number: Optional[str] = None,
    book_condition: Optional[str] = None,
    status: Optional[str] = None,
    notes: Optional[str] = None,
) -> BookCopy:
    with session_scope() as session:
        copy = session.get(BookCopy, copy_id)
        if not copy:
            raise ValueError("Book copy not found.")
        if barcode_value and barcode_value.strip():
            bc = validate_barcode(barcode_value, "Book Barcode")
            if bc != copy.barcode and is_barcode_in_use(bc, session=session):
                raise ValueError(f"Barcode '{bc}' is already assigned to another record.")
            copy.barcode = bc
        if shelf_number is not None:
            copy.shelf_number = shelf_number.strip() or None
        if rack_number is not None:
            copy.rack_number = rack_number.strip() or None
        if book_condition:
            copy.book_condition = book_condition
        if status:
            if copy.status == "Issued" and status != "Issued":
                active_issue = session.scalar(
                    select(IssueTransaction).where(
                        IssueTransaction.book_copy_id == copy.id,
                        IssueTransaction.status.in_(["Issued", "Overdue"]),
                    )
                )
                if active_issue and status == "Available":
                    raise ValueError("Cannot mark copy Available while it has an active issue transaction.")
            copy.status = status
        if notes is not None:
            copy.notes = notes.strip() or None

        log_audit(session, actor, "BOOK_COPY_UPDATED", "BookCopy", copy.id, {"status": copy.status, "barcode": copy.barcode})
        return copy


def get_book_title_detail_in_session(session, title_id: int) -> BookTitle:
    return session.scalar(
        select(BookTitle)
        .options(
            joinedload(BookTitle.author),
            joinedload(BookTitle.publisher),
            joinedload(BookTitle.category),
            joinedload(BookTitle.course_collection),
            joinedload(BookTitle.access_policy),
            joinedload(BookTitle.allowed_courses),
            joinedload(BookTitle.copies),
        )
        .where(BookTitle.id == title_id)
    )


def get_book_title_detail(title_id: int) -> Optional[BookTitle]:
    with session_scope() as session:
        return get_book_title_detail_in_session(session, title_id)


def search_books(
    query: str = "",
    course_collection_id: Optional[int] = None,
    category_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    limit: int = 300,
) -> List[BookTitle]:
    with session_scope() as session:
        stmt = (
            select(BookTitle)
            .join(Author, BookTitle.author_id == Author.id)
            .options(
                joinedload(BookTitle.author),
                joinedload(BookTitle.publisher),
                joinedload(BookTitle.category),
                joinedload(BookTitle.course_collection),
                joinedload(BookTitle.access_policy),
                joinedload(BookTitle.allowed_courses),
                joinedload(BookTitle.copies),
            )
            .order_by(BookTitle.title)
        )
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            copy_subq = select(BookCopy.book_title_id).where(
                or_(BookCopy.barcode.ilike(like), BookCopy.accession_number.ilike(like))
            )
            stmt = stmt.where(
                or_(
                    BookTitle.title.ilike(like),
                    BookTitle.isbn.ilike(like),
                    BookTitle.subject.ilike(like),
                    Author.name.ilike(like),
                    BookTitle.id.in_(copy_subq),
                )
            )
        if course_collection_id:
            stmt = stmt.where(BookTitle.course_collection_id == course_collection_id)
        if category_id:
            stmt = stmt.where(BookTitle.category_id == category_id)
        if status_filter and status_filter != "All":
            status_subq = select(BookCopy.book_title_id).where(BookCopy.status == status_filter)
            stmt = stmt.where(BookTitle.id.in_(status_subq))

        return list(session.scalars(stmt.limit(limit)).unique().all())


def lookup_copy_by_barcode(barcode_value: str) -> Optional[Dict[str, Any]]:
    """
    Scan/lookup a physical book copy by barcode or accession number.
    Returns structured dict including title details and active borrowing info if issued.
    """
    val = (barcode_value or "").strip()
    if not val:
        return None
    with session_scope() as session:
        copy = session.scalar(
            select(BookCopy)
            .options(
                joinedload(BookCopy.book_title).joinedload(BookTitle.author),
                joinedload(BookCopy.book_title).joinedload(BookTitle.category),
                joinedload(BookCopy.book_title).joinedload(BookTitle.course_collection),
                joinedload(BookCopy.book_title).joinedload(BookTitle.access_policy),
                joinedload(BookCopy.book_title).joinedload(BookTitle.allowed_courses),
            )
            .where(or_(BookCopy.barcode == val, BookCopy.accession_number == val))
        )
        if not copy:
            return None

        active_issue = session.scalar(
            select(IssueTransaction)
            .options(joinedload(IssueTransaction.student).joinedload(Student.course))
            .where(
                IssueTransaction.book_copy_id == copy.id,
                IssueTransaction.status.in_(["Issued", "Overdue"]),
            )
        )
        return {
            "copy": copy,
            "title": copy.book_title,
            "active_issue": active_issue,
        }


def list_all_copies(status_filter: Optional[str] = None, query: str = "", limit: int = 500) -> List[BookCopy]:
    with session_scope() as session:
        stmt = (
            select(BookCopy)
            .join(BookTitle, BookCopy.book_title_id == BookTitle.id)
            .join(Author, BookTitle.author_id == Author.id)
            .options(
                joinedload(BookCopy.book_title).joinedload(BookTitle.author),
                joinedload(BookCopy.book_title).joinedload(BookTitle.category),
                joinedload(BookCopy.book_title).joinedload(BookTitle.course_collection),
            )
            .order_by(BookCopy.accession_number)
        )
        if status_filter and status_filter != "All":
            stmt = stmt.where(BookCopy.status == status_filter)
        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            stmt = stmt.where(
                or_(
                    BookCopy.barcode.ilike(like),
                    BookCopy.accession_number.ilike(like),
                    BookTitle.title.ilike(like),
                    BookTitle.isbn.ilike(like),
                    Author.name.ilike(like),
                )
            )
        return list(session.scalars(stmt.limit(limit)).unique().all())


def import_books_from_excel(actor: Optional[UserSession], file_path: str | Path) -> Tuple[int, List[str]]:
    """
    Import books & copies from Excel.
    Expected columns: title, author, category, isbn (opt), publisher (opt), course_collection (opt),
    access_policy (opt), copies (opt, default 1), shelf_number (opt), rack_number (opt), price (opt), barcode (opt)
    """
    rows = read_excel_rows(file_path)
    if not rows:
        raise ValueError("Excel file has no data rows.")

    with session_scope() as session:
        cats_by_name = {c.name.lower(): c for c in session.scalars(select(Category)).all()}
        default_cat = session.scalar(select(Category).order_by(Category.id))
        courses_by_code = {c.code.upper(): c for c in session.scalars(select(Course)).all()}

    imported = 0
    errors: List[str] = []
    for idx, row in enumerate(rows, start=2):
        try:
            cat_name = str(row.get("category") or "").strip().lower()
            cat = cats_by_name.get(cat_name) or default_cat
            if not cat:
                raise ValueError("No book category available.")

            ccode = str(row.get("course_collection") or row.get("course") or "").strip().upper()
            course_col_id = courses_by_code[ccode].id if ccode in courses_by_code else None

            pol_raw = str(row.get("access_policy") or "ALL_COURSES").strip().upper().replace(" ", "_")
            if pol_raw not in ("ALL_COURSES", "SELECTED_COURSES", "OWN_COURSE_ONLY", "REFERENCE_ONLY"):
                pol_raw = "ALL_COURSES"

            create_book_title_with_copies(
                actor,
                title=str(row.get("title") or ""),
                author_name=str(row.get("author") or ""),
                category_id=cat.id,
                isbn=str(row.get("isbn") or ""),
                publisher_name=str(row.get("publisher") or ""),
                edition=str(row.get("edition") or ""),
                publication_year=row.get("publication_year") or "",
                subject=str(row.get("subject") or ""),
                course_collection_id=course_col_id,
                access_policy_code=pol_raw,
                num_copies=row.get("copies") or row.get("num_copies") or 1,
                explicit_barcode=str(row.get("barcode") or ""),
                explicit_accession_number=str(row.get("accession_number") or ""),
                shelf_number=str(row.get("shelf_number") or ""),
                rack_number=str(row.get("rack_number") or ""),
                price=row.get("price") or "0.00",
            )
            imported += 1
        except Exception as exc:
            errors.append(f"Row {idx}: {exc}")
    return imported, errors


def export_catalog_to_excel(output_path: str | Path, copies: List[BookCopy]) -> Path:
    college_name = get_setting("college_name", "LibraryPro")
    cols = [
        "Accession No",
        "Barcode",
        "Title",
        "Author",
        "ISBN",
        "Category",
        "Course Collection",
        "Access Policy",
        "Shelf / Rack",
        "Condition",
        "Status",
        "Price",
    ]
    rows = [
        [
            c.accession_number,
            c.barcode,
            c.book_title.title,
            c.book_title.author.name if c.book_title.author else "",
            c.book_title.isbn or "",
            c.book_title.category.name if c.book_title.category else "",
            c.book_title.course_collection.code if c.book_title.course_collection else "General",
            c.book_title.access_policy_code,
            f"{c.shelf_number or '-'} / {c.rack_number or '-'}",
            c.book_condition,
            c.status,
            float(c.price),
        ]
        for c in copies
    ]
    return export_tabular_excel(
        output_path,
        sheet_name="Book Catalog",
        college_name=college_name,
        report_title="Library Book Catalogue & Copies",
        columns=cols,
        rows=rows,
    )
