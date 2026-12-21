"""
Acquisitions, Suppliers, Purchases/Invoices, Stock Verification, Damaged/Lost/Disposal service.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.orm import joinedload

from database.connection import session_scope
from database.models import (
    BookCopy,
    BookTitle,
    InventoryRecord,
    Purchase,
    Supplier,
)
from services.auth_service import log_audit
from services.book_service import _add_copies_in_session
from utils.security import UserSession
from utils.validators import parse_date_flexible, parse_decimal, parse_positive_int, require_non_empty, validate_email


def list_suppliers() -> List[Supplier]:
    with session_scope() as session:
        return list(session.scalars(select(Supplier).order_by(Supplier.name)).all())


def create_supplier(
    actor: Optional[UserSession],
    *,
    name: str,
    contact_person: str = "",
    phone: str = "",
    email: str = "",
    address: str = "",
    tax_id: str = "",
) -> Supplier:
    n = require_non_empty(name, "Supplier Name")
    cleaned_email = validate_email(email, required=False)
    with session_scope() as session:
        if session.scalar(select(Supplier).where(Supplier.name == n)):
            raise ValueError(f"Supplier '{n}' already exists.")
        sup = Supplier(
            name=n,
            contact_person=contact_person.strip() or None,
            phone=phone.strip() or None,
            email=cleaned_email,
            address=address.strip() or None,
            tax_id=tax_id.strip() or None,
        )
        session.add(sup)
        session.flush()
        log_audit(session, actor, "SUPPLIER_CREATED", "Supplier", sup.id, {"name": n})
        return sup


def list_purchases() -> List[Purchase]:
    with session_scope() as session:
        return list(
            session.scalars(
                select(Purchase).options(joinedload(Purchase.supplier)).order_by(desc(Purchase.purchase_date), desc(Purchase.id))
            )
            .unique()
            .all()
        )


def record_purchase_with_copies(
    actor: Optional[UserSession],
    *,
    invoice_number: str,
    supplier_id: int,
    purchase_date_val: date | str,
    book_title_id: int,
    quantity: int | str,
    unit_price: Decimal | str,
    shelf_number: str = "",
    rack_number: str = "",
    notes: str = "",
) -> Purchase:
    inv = require_non_empty(invoice_number, "Invoice Number").upper()
    pdate = parse_date_flexible(purchase_date_val, "Purchase Date")
    qty = parse_positive_int(quantity, "Quantity")
    uprice = parse_decimal(unit_price, "Unit Price", allow_zero=True)
    total_amt = (uprice * Decimal(qty)).quantize(Decimal("0.01"))

    with session_scope() as session:
        if session.scalar(select(Purchase).where(Purchase.invoice_number == inv)):
            raise ValueError(f"Invoice number '{inv}' already exists.")
        sup = session.get(Supplier, supplier_id)
        if not sup:
            raise ValueError("Supplier not found.")
        bt = session.get(BookTitle, book_title_id)
        if not bt:
            raise ValueError("Book title not found.")

        purchase = Purchase(
            invoice_number=inv,
            supplier_id=supplier_id,
            purchase_date=pdate,
            total_amount=total_amt,
            notes=notes.strip() or None,
            created_by_user_id=actor.user_id if actor else None,
        )
        session.add(purchase)
        session.flush()

        _add_copies_in_session(
            session,
            book_title_id,
            count=qty,
            shelf_number=shelf_number,
            rack_number=rack_number,
            price=uprice,
            purchase_date=pdate,
            supplier_id=supplier_id,
            purchase_id=purchase.id,
            book_condition="New",
        )
        log_audit(
            session,
            actor,
            "PURCHASE_RECORDED",
            "Purchase",
            purchase.id,
            {"invoice": inv, "qty": qty, "total": str(total_amt)},
        )
        return purchase


def get_acquisition_summary() -> Dict[str, Any]:
    with session_scope() as session:
        total_expenditure = session.scalar(select(func.coalesce(func.sum(Purchase.total_amount), 0))) or Decimal("0.00")
        total_invoices = int(session.scalar(select(func.count(Purchase.id))) or 0)
        damaged_count = int(session.scalar(select(func.count(BookCopy.id)).where(BookCopy.status == "Damaged")) or 0)
        lost_count = int(session.scalar(select(func.count(BookCopy.id)).where(BookCopy.status == "Lost")) or 0)
        missing_count = int(session.scalar(select(func.count(BookCopy.id)).where(BookCopy.status == "Missing")) or 0)
        disposed_count = int(session.scalar(select(func.count(BookCopy.id)).where(BookCopy.status == "Disposed")) or 0)
        return {
            "total_expenditure": Decimal(str(total_expenditure)).quantize(Decimal("0.01")),
            "total_invoices": total_invoices,
            "damaged": damaged_count,
            "lost": lost_count,
            "missing": missing_count,
            "disposed": disposed_count,
        }


def record_stock_verification(
    actor: Optional[UserSession],
    *,
    audit_name: str,
    copy_barcode: str,
    observed_status: str,
    notes: str = "",
) -> InventoryRecord:
    aname = require_non_empty(audit_name, "Audit / Verification Name")
    bc = require_non_empty(copy_barcode, "Book Copy Barcode")
    with session_scope() as session:
        copy = session.scalar(select(BookCopy).where((BookCopy.barcode == bc) | (BookCopy.accession_number == bc)))
        if not copy:
            raise ValueError(f"Book copy '{bc}' not found.")

        rec = InventoryRecord(
            audit_name=aname,
            book_copy_id=copy.id,
            expected_status=copy.status,
            observed_status=observed_status,
            verified_by_user_id=actor.user_id if actor else None,
            verified_at=datetime.now(timezone.utc),
            notes=notes.strip() or None,
        )
        if observed_status in ("Missing", "Damaged", "Disposed"):
            if copy.status != "Issued":
                copy.status = observed_status
                if observed_status in ("Damaged", "Disposed"):
                    copy.book_condition = observed_status
        elif observed_status == "Present" and copy.status == "Missing":
            copy.status = "Available"

        session.add(rec)
        session.flush()
        log_audit(
            session,
            actor,
            "STOCK_VERIFIED",
            "InventoryRecord",
            rec.id,
            {"audit": aname, "barcode": copy.barcode, "observed": observed_status},
        )
        return rec


def list_inventory_records(audit_name: str = "", limit: int = 200) -> List[InventoryRecord]:
    with session_scope() as session:
        stmt = (
            select(InventoryRecord)
            .options(joinedload(InventoryRecord.book_copy).joinedload(BookCopy.book_title))
            .order_by(desc(InventoryRecord.verified_at))
        )
        if audit_name.strip():
            stmt = stmt.where(InventoryRecord.audit_name.ilike(f"%{audit_name.strip()}%"))
        return list(session.scalars(stmt.limit(limit)).unique().all())
