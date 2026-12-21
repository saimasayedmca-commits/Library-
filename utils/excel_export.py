"""
OpenPyXL Excel export and import helpers for LibraryPro.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def export_tabular_excel(
    output_path: str | Path,
    *,
    sheet_name: str = "Report",
    college_name: str = "LibraryPro",
    report_title: str = "Library Report",
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    metadata_lines: Optional[List[str]] = None,
    totals_row: Optional[Sequence[Any]] = None,
) -> Path:
    """Create a cleanly styled Excel workbook with metadata header, frozen header row, and auto-fit columns."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    title_font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=11, bold=True, color="059669")
    meta_font = Font(name="Calibri", size=9, italic=True, color="475569")
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    hdr_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    tot_fill = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    row_idx = 1
    ws.cell(row=row_idx, column=1, value=college_name).font = title_font
    row_idx += 1
    ws.cell(row=row_idx, column=1, value=report_title).font = sub_font
    row_idx += 1
    ws.cell(row=row_idx, column=1, value=f"Generated: {datetime.now().strftime('%d %b %Y %I:%M %p')}").font = meta_font
    row_idx += 1
    if metadata_lines:
        for line in metadata_lines:
            ws.cell(row=row_idx, column=1, value=line).font = meta_font
            row_idx += 1
    row_idx += 1

    header_row = row_idx
    for col_idx, col_name in enumerate(columns, start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=str(col_name))
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.border = border
        cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[header_row].height = 24
    ws.freeze_panes = f"A{header_row + 1}"

    data_row = header_row + 1
    for idx, row_vals in enumerate(rows):
        for col_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=data_row, column=col_idx, value=val)
            cell.border = border
            cell.alignment = Alignment(vertical="center")
            if idx % 2 == 1:
                cell.fill = alt_fill
        data_row += 1

    if totals_row is not None:
        for col_idx, val in enumerate(totals_row, start=1):
            cell = ws.cell(row=data_row, column=col_idx, value=val)
            cell.font = Font(name="Calibri", size=10, bold=True, color="065F46")
            cell.fill = tot_fill
            cell.border = border

    # Auto-fit column widths
    for col_idx in range(1, len(columns) + 1):
        max_len = len(str(columns[col_idx - 1]))
        for r in range(header_row + 1, data_row + (1 if totals_row is not None else 0)):
            val = ws.cell(row=r, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 45)

    wb.save(str(out))
    return out


def read_excel_rows(file_path: str | Path) -> List[Dict[str, Any]]:
    """Read first worksheet of an Excel file into a list of dicts keyed by normalized lowercase headers."""
    wb = openpyxl.load_workbook(str(file_path), read_only=True, data_only=True)
    try:
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        headers_raw = next(rows_iter, None)
        if not headers_raw:
            return []
        headers = [str(h).strip().lower().replace(" ", "_") if h is not None else f"col_{i}" for i, h in enumerate(headers_raw)]
        records: List[Dict[str, Any]] = []
        for row in rows_iter:
            if row is None or all(v is None or str(v).strip() == "" for v in row):
                continue
            item = {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}
            records.append(item)
        return records
    finally:
        wb.close()
