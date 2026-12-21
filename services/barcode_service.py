"""
Real Code 128 barcode generation, uniqueness validation, student ID card rendering,
and printable multi-label barcode sheets (PDF / PNG) for LibraryPro.
"""
from __future__ import annotations

import secrets
from io import BytesIO
from pathlib import Path
from typing import List, Optional, Tuple

import barcode
from barcode.writer import ImageWriter
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import get_app_data_dir
from database.connection import session_scope
from database.models import BookCopy, Student
from services.settings_service import get_setting


LABEL_SIZES = {
    "Small (38 x 25 mm)": (38 * mm, 25 * mm),
    "Medium (50 x 25 mm)": (50 * mm, 25 * mm),
    "Large (65 x 35 mm)": (65 * mm, 35 * mm),
}


def is_barcode_in_use(barcode_value: str, session: Optional[Session] = None) -> bool:
    """Check globally across both students and book copies to prevent cross-entity collisions."""
    val = barcode_value.strip()
    if session is not None:
        if session.scalar(select(Student.id).where(Student.barcode == val)):
            return True
        if session.scalar(select(BookCopy.id).where(BookCopy.barcode == val)):
            return True
        return False

    with session_scope() as s:
        if s.scalar(select(Student.id).where(Student.barcode == val)):
            return True
        if s.scalar(select(BookCopy.id).where(BookCopy.barcode == val)):
            return True
        return False


def generate_unique_barcode(prefix: str, session: Optional[Session] = None) -> str:
    """Generate a guaranteed-unique barcode value with the given prefix."""
    clean_prefix = (prefix or "LP").strip().upper()
    for _ in range(50):
        candidate = f"{clean_prefix}{secrets.randbelow(90000000) + 10000000}"
        if not is_barcode_in_use(candidate, session=session):
            return candidate
    raise RuntimeError("Failed to generate a unique barcode after 50 attempts.")


def render_code128_image(code_value: str, module_width: float = 0.35, module_height: float = 12.0, write_text: bool = True) -> Image.Image:
    """Render a Code 128 barcode as an RGB PIL Image."""
    code128_cls = barcode.get_barcode_class("code128")
    writer = ImageWriter()
    bc = code128_cls(code_value, writer=writer)
    buf = BytesIO()
    options = {
        "module_width": module_width,
        "module_height": module_height,
        "quiet_zone": 3.0,
        "font_size": 10,
        "text_distance": 3.5,
        "write_text": write_text,
        "background": "white",
        "foreground": "black",
    }
    bc.write(buf, options=options)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def save_barcode_png(code_value: str, target_path: Optional[Path] = None) -> Path:
    img = render_code128_image(code_value)
    out = target_path or (get_app_data_dir() / "barcodes" / f"{code_value}.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, format="PNG")
    return out


def export_barcode_labels_pdf(
    output_path: str | Path,
    items: List[Tuple[str, str, str]],  # [(barcode_val, top_label, sub_label), ...]
    label_size_name: str = "Medium (50 x 25 mm)",
    copies_per_item: int = 1,
) -> Path:
    """
    Generate an A4 printable PDF sheet of Code 128 barcode labels.
    Each item is (barcode_value, title_or_name, sub_text_e.g._accession_or_course).
    """
    if not items:
        raise ValueError("Select at least one barcode item to print.")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    lbl_w, lbl_h = LABEL_SIZES.get(label_size_name, LABEL_SIZES["Medium (50 x 25 mm)"])
    page_w, page_h = A4
    margin_x = 10 * mm
    margin_y = 12 * mm
    gap_x = 4 * mm
    gap_y = 4 * mm

    cols = max(1, int((page_w - 2 * margin_x + gap_x) // (lbl_w + gap_x)))
    rows = max(1, int((page_h - 2 * margin_y + gap_y) // (lbl_h + gap_y)))

    expanded: List[Tuple[str, str, str]] = []
    for item in items:
        for _ in range(max(1, copies_per_item)):
            expanded.append(item)

    c = canvas.Canvas(str(out), pagesize=A4)
    idx = 0
    for code_val, top_lbl, sub_lbl in expanded:
        pos_on_page = idx % (cols * rows)
        if idx > 0 and pos_on_page == 0:
            c.showPage()
        col = pos_on_page % cols
        row = pos_on_page // cols
        x = margin_x + col * (lbl_w + gap_x)
        y = page_h - margin_y - (row + 1) * lbl_h - row * gap_y

        # Label border (light cut guide)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.5)
        c.roundRect(x, y, lbl_w, lbl_h, 2 * mm, stroke=1, fill=0)

        # Header text
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(x + 2.5 * mm, y + lbl_h - 4.2 * mm, (top_lbl or "")[:30])

        c.setFillColor(colors.HexColor("#475569"))
        c.setFont("Helvetica", 5.5)
        c.drawString(x + 2.5 * mm, y + lbl_h - 7.2 * mm, (sub_lbl or "")[:34])

        # Barcode image
        bc_img = render_code128_image(code_val, module_width=0.30, module_height=9.0, write_text=True)
        bc_buf = BytesIO()
        bc_img.save(bc_buf, format="PNG")
        bc_buf.seek(0)
        img_w = lbl_w - 5 * mm
        img_h = lbl_h - 10 * mm
        c.drawImage(ImageReader(bc_buf), x + 2.5 * mm, y + 1.5 * mm, width=img_w, height=img_h, preserveAspectRatio=True, anchor="c")

        idx += 1

    c.save()
    return out


def generate_student_id_card_pdf(
    output_path: str | Path,
    *,
    student_id: str,
    roll_number: str,
    full_name: str,
    course_name: str,
    semester_name: str,
    academic_year: str,
    barcode_value: str,
    photo_path: Optional[str] = None,
) -> Path:
    """Generate a printable CR80-sized (85.6 x 54 mm) Library Membership Card PDF on A4."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    college_name = get_setting("college_name", "College Library")
    library_name = get_setting("library_name", "Central Library")

    c = canvas.Canvas(str(out), pagesize=A4)
    page_w, page_h = A4
    card_w, card_h = 90 * mm, 56 * mm
    x = (page_w - card_w) / 2
    y = page_h - 80 * mm

    # Card outer border
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#059669"))
    c.setLineWidth(1.2)
    c.roundRect(x, y, card_w, card_h, 3 * mm, stroke=1, fill=1)

    # Top banner
    c.setFillColor(colors.HexColor("#059669"))
    c.roundRect(x, y + card_h - 13 * mm, card_w, 13 * mm, 2 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(x + 4 * mm, y + card_h - 5.5 * mm, college_name[:42])
    c.setFont("Helvetica", 7)
    c.drawString(x + 4 * mm, y + card_h - 10 * mm, f"{library_name} — STUDENT LIBRARY CARD")

    # Optional photo box
    photo_x = x + 4 * mm
    photo_y = y + 17 * mm
    photo_w, photo_h = 18 * mm, 22 * mm
    if photo_path and Path(photo_path).exists():
        c.drawImage(photo_path, photo_x, photo_y, width=photo_w, height=photo_h, preserveAspectRatio=True)
    else:
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setFillColor(colors.HexColor("#F1F5F9"))
        c.rect(photo_x, photo_y, photo_w, photo_h, stroke=1, fill=1)
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont("Helvetica", 6.5)
        c.drawCentredString(photo_x + photo_w / 2, photo_y + photo_h / 2, "PHOTO")

    # Details
    tx = photo_x + photo_w + 4 * mm
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(tx, y + 36 * mm, full_name[:28])
    c.setFont("Helvetica", 7.5)
    c.setFillColor(colors.HexColor("#334155"))
    c.drawString(tx, y + 31 * mm, f"Student ID: {student_id}")
    c.drawString(tx, y + 26.5 * mm, f"Roll No: {roll_number}")
    c.drawString(tx, y + 22 * mm, f"Course: {course_name} ({semester_name})")
    c.drawString(tx, y + 17.5 * mm, f"Academic Year: {academic_year}")

    # Barcode strip at bottom
    bc_img = render_code128_image(barcode_value, module_width=0.35, module_height=9.0, write_text=True)
    bc_buf = BytesIO()
    bc_img.save(bc_buf, format="PNG")
    bc_buf.seek(0)
    c.drawImage(ImageReader(bc_buf), x + 8 * mm, y + 2 * mm, width=card_w - 16 * mm, height=13 * mm, preserveAspectRatio=True, anchor="c")

    c.save()
    return out
