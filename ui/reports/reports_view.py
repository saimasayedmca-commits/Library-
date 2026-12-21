"""
Reports & Analytics Screen:
1. Student-Wise Report (individual history, totals, fines, filters, PDF/Excel/Print)
2. Course-Wise Reports (per-course & all-course statistics, borrowing, overdue, fines)
3. Central Reports (Daily Issue/Return, Monthly/Annual, Most/Least Borrowed, Inventory, Acquisitions)
"""
from __future__ import annotations

import os
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tkinter import filedialog
from typing import Dict, Optional

import customtkinter as ctk

from config import get_app_data_dir
from services.book_service import list_categories
from services.course_service import list_courses
from services.report_service import (
    export_central_report_file,
    export_student_report,
    generate_central_report,
    generate_course_wise_report,
    generate_student_wise_report,
)
from services.settings_service import get_setting, list_academic_years
from services.student_service import search_students
from ui import theme
from ui.components import Card, PageHeader, SortableTable
from utils.excel_export import export_tabular_excel
from utils.helpers import format_currency
from utils.pdf_export import export_tabular_pdf
from utils.security import UserSession
from utils.validators import parse_date_flexible


class ReportsView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self._stu_report_data = None
        self._course_report_data = None
        self._central_report_data = None

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        PageHeader(
            self,
            "Reports & Analytics",
            "Generate student-wise, course-wise, and college-wide library reports with PDF/Excel exports and printing",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 12))

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=theme.BG_SURFACE,
            segmented_button_fg_color=theme.BG_SUBTLE,
            segmented_button_selected_color=theme.PRIMARY,
        )
        self.tabs.grid(row=1, column=0, sticky="nsew")

        t_stu = self.tabs.add("Student-Wise Report")
        t_crs = self.tabs.add("Course-Wise Reports")
        t_cen = self.tabs.add("Central Reports")

        self._build_student_tab(t_stu)
        self._build_course_tab(t_crs)
        self._build_central_tab(t_cen)

    # =========================================================================
    # TAB 1: STUDENT-WISE REPORT
    # =========================================================================
    def _build_student_tab(self, parent) -> None:
        parent.grid_rowconfigure(2, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        flt = Card(parent)
        flt.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        r1 = ctk.CTkFrame(flt, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=(10, 6))

        self.stu_search_ent = ctk.CTkEntry(r1, width=210, height=32, placeholder_text="Search student ID / name / barcode...")
        self.stu_search_ent.pack(side="left", padx=(0, 6))
        self.stu_search_ent.bind("<Return>", lambda _e: self._reload_student_dropdown())
        ctk.CTkButton(r1, text="Find", width=65, height=32, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._reload_student_dropdown).pack(side="left", padx=(0, 10))

        self.stu_map: Dict[str, int] = {}
        self.stu_var = ctk.StringVar(value="")
        self.stu_menu = ctk.CTkOptionMenu(r1, values=["Select Student"], variable=self.stu_var, width=260, height=32)
        self.stu_menu.pack(side="left", padx=4)

        years = list_academic_years()
        self.stu_ay_map: Dict[str, Optional[int]] = {"All Academic Years": None}
        for y in years:
            self.stu_ay_map[y.year_label] = y.id
        self.stu_ay_var = ctk.StringVar(value="All Academic Years")
        ctk.CTkOptionMenu(r1, values=list(self.stu_ay_map.keys()), variable=self.stu_ay_var, width=140, height=32).pack(side="left", padx=4)

        cats = list_categories()
        self.stu_cat_map: Dict[str, Optional[int]] = {"All Categories": None}
        for c in cats:
            self.stu_cat_map[c.name] = c.id
        self.stu_cat_var = ctk.StringVar(value="All Categories")
        ctk.CTkOptionMenu(r1, values=list(self.stu_cat_map.keys()), variable=self.stu_cat_var, width=150, height=32).pack(side="left", padx=4)

        r2 = ctk.CTkFrame(flt, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkLabel(r2, text="From:", font=theme.font(11, "bold")).pack(side="left", padx=(0, 4))
        self.stu_from_ent = ctk.CTkEntry(r2, width=105, height=30, placeholder_text="YYYY-MM-DD")
        self.stu_from_ent.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(r2, text="To:", font=theme.font(11, "bold")).pack(side="left", padx=(0, 4))
        self.stu_to_ent = ctk.CTkEntry(r2, width=105, height=30, placeholder_text="YYYY-MM-DD")
        self.stu_to_ent.pack(side="left", padx=(0, 12))

        ctk.CTkButton(r2, text="Preview Report", width=130, height=32, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(12, "bold"), command=self._run_student_report).pack(side="left", padx=4)
        ctk.CTkButton(r2, text="Export PDF", width=100, height=32, fg_color=theme.BLUE, text_color="#FFFFFF", command=lambda: self._export_student("pdf")).pack(side="right", padx=4)
        ctk.CTkButton(r2, text="Export Excel", width=105, height=32, fg_color=theme.TEAL, text_color="#FFFFFF", command=lambda: self._export_student("excel")).pack(side="right", padx=4)
        ctk.CTkButton(r2, text="Print PDF", width=95, height=32, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._print_student_pdf).pack(side="right", padx=4)

        self.stu_summary_lbl = ctk.CTkLabel(
            parent,
            text="Select a student and click 'Preview Report' to view live borrowing & fine totals.",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            justify="left",
        )
        self.stu_summary_lbl.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 6))

        self.stu_table = SortableTable(
            parent,
            columns=[
                ("tx", "Tx Code", 130),
                ("title", "Book Title", 210),
                ("cat", "Category", 120),
                ("bc", "Barcode", 110),
                ("idate", "Issue Date", 90),
                ("ddate", "Due Date", 90),
                ("rdate", "Return Date", 90),
                ("status", "Status", 80),
                ("fine", "Fine", 80),
            ],
            empty_message="No borrowing transactions match the selected student & filters.",
        )
        self.stu_table.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self._reload_student_dropdown()

    def _reload_student_dropdown(self) -> None:
        students = search_students(query=self.stu_search_ent.get(), limit=200)
        self.stu_map = {f"{s.student_id} — {s.full_name} ({s.course.code if s.course else ''})": s.id for s in students}
        vals = list(self.stu_map.keys()) or ["No students found"]
        self.stu_menu.configure(values=vals)
        self.stu_var.set(vals[0])

    def _run_student_report(self) -> None:
        spk = self.stu_map.get(self.stu_var.get())
        if not spk:
            self.toast.show("Select a valid student first.", "warning")
            return
        try:
            sdate = parse_date_flexible(self.stu_from_ent.get(), "From Date") if self.stu_from_ent.get().strip() else None
            edate = parse_date_flexible(self.stu_to_ent.get(), "To Date") if self.stu_to_ent.get().strip() else None
            data = generate_student_wise_report(
                spk,
                academic_year_id=self.stu_ay_map.get(self.stu_ay_var.get()),
                category_id=self.stu_cat_map.get(self.stu_cat_var.get()),
                start_date=sdate,
                end_date=edate,
            )
            self._stu_report_data = data
            stu = data["student"]
            sm = data["summary"]
            curr = get_setting("currency_symbol", "₹")
            self.stu_summary_lbl.configure(
                text=(
                    f"{stu.full_name} ({stu.student_id} / {stu.roll_number})  |  Course: {stu.course.code if stu.course else '—'} "
                    f"({stu.semester.name if stu.semester else '—'})  |  Year: {stu.academic_year.year_label if stu.academic_year else '—'}\n"
                    f"Unique Books: {sm['total_books_ever_borrowed']}  |  Transactions: {sm['total_borrowing_transactions']}  |  "
                    f"Returned: {sm['total_books_returned']}  |  Issued: {sm['currently_issued_books']}  |  Overdue: {sm['overdue_books']}  |  "
                    f"Fines Total: {format_currency(sm['total_fines_generated'], curr)}  |  Paid: {format_currency(sm['total_fines_paid'], curr)}  |  "
                    f"Outstanding: {format_currency(sm['outstanding_fines'], curr)}"
                ),
                text_color=theme.TEXT_PRIMARY,
            )
            self.stu_table.set_rows(
                [
                    (
                        t.id,
                        [
                            t.transaction_code,
                            t.book_copy.book_title.title,
                            t.book_copy.book_title.category.name if t.book_copy.book_title.category else "—",
                            t.book_copy.barcode,
                            t.issue_date.isoformat(),
                            t.due_date.isoformat(),
                            t.return_date.isoformat() if t.return_date else "—",
                            t.status,
                            format_currency(t.return_record.fine_amount if t.return_record else 0, curr),
                        ],
                    )
                    for t in data["transactions"]
                ]
            )
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _export_student(self, fmt: str) -> None:
        if not self._stu_report_data:
            self._run_student_report()
        if not self._stu_report_data:
            return
        stu = self._stu_report_data["student"]
        ext = ".xlsx" if fmt == "excel" else ".pdf"
        out = filedialog.asksaveasfilename(
            defaultextension=ext,
            initialfile=f"Student_Report_{stu.student_id}_{date.today().isoformat()}{ext}",
            filetypes=[("Excel", "*.xlsx")] if fmt == "excel" else [("PDF", "*.pdf")],
        )
        if not out:
            return
        try:
            p = export_student_report(self._stu_report_data, out, fmt=fmt, academic_year_label=self.stu_ay_var.get())
            self.toast.show(f"Saved {p.name}", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _print_student_pdf(self) -> None:
        if not self._stu_report_data:
            self._run_student_report()
        if not self._stu_report_data:
            return
        stu = self._stu_report_data["student"]
        out = get_app_data_dir() / "exports" / f"Print_Student_{stu.student_id}.pdf"
        p = export_student_report(self._stu_report_data, out, fmt="pdf", academic_year_label=self.stu_ay_var.get())
        try:
            os.startfile(str(p))
        except Exception:
            self.toast.show(f"PDF generated at {p}", "info")

    # =========================================================================
    # TAB 2: COURSE-WISE REPORTS
    # =========================================================================
    def _build_course_tab(self, parent) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        flt = Card(parent)
        flt.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        r = ctk.CTkFrame(flt, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)

        courses = list_courses()
        self.crs_map: Dict[str, Optional[int]] = {"All Courses (College-Wide)": None}
        for c in courses:
            self.crs_map[f"{c.code} — {c.name}"] = c.id
        self.crs_var = ctk.StringVar(value="All Courses (College-Wide)")
        ctk.CTkOptionMenu(r, values=list(self.crs_map.keys()), variable=self.crs_var, width=210, height=32).pack(side="left", padx=(0, 6))

        years = list_academic_years()
        self.crs_ay_map: Dict[str, Optional[int]] = {"All Academic Years": None}
        for y in years:
            self.crs_ay_map[y.year_label] = y.id
        self.crs_ay_var = ctk.StringVar(value="All Academic Years")
        ctk.CTkOptionMenu(r, values=list(self.crs_ay_map.keys()), variable=self.crs_ay_var, width=140, height=32).pack(side="left", padx=4)

        self.crs_from = ctk.CTkEntry(r, width=100, height=32, placeholder_text="From YYYY-MM-DD")
        self.crs_from.pack(side="left", padx=4)
        self.crs_to = ctk.CTkEntry(r, width=100, height=32, placeholder_text="To YYYY-MM-DD")
        self.crs_to.pack(side="left", padx=4)

        ctk.CTkButton(r, text="Generate", width=95, height=32, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._run_course_report).pack(side="left", padx=6)
        ctk.CTkButton(r, text="Export PDF", width=95, height=32, fg_color=theme.BLUE, text_color="#FFFFFF", command=lambda: self._export_course("pdf")).pack(side="right", padx=4)
        ctk.CTkButton(r, text="Export Excel", width=100, height=32, fg_color=theme.TEAL, text_color="#FFFFFF", command=lambda: self._export_course("excel")).pack(side="right", padx=4)

        self.crs_table = SortableTable(
            parent,
            columns=[
                ("code", "Course", 80),
                ("name", "Course Name", 190),
                ("stu", "Students (Act)", 100),
                ("col", "Collection Titles", 105),
                ("tot", "Total Borrowed", 100),
                ("ret", "Returned", 80),
                ("act", "Issued", 70),
                ("ov", "Overdue", 75),
                ("fass", "Fine Assessed", 100),
                ("funp", "Fine Unpaid", 95),
            ],
            empty_message="Click 'Generate' to compute course-wise statistics.",
        )
        self.crs_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

    def _run_course_report(self) -> None:
        try:
            sdate = parse_date_flexible(self.crs_from.get(), "From Date") if self.crs_from.get().strip() else None
            edate = parse_date_flexible(self.crs_to.get(), "To Date") if self.crs_to.get().strip() else None
            data = generate_course_wise_report(
                course_id=self.crs_map.get(self.crs_var.get()),
                academic_year_id=self.crs_ay_map.get(self.crs_ay_var.get()),
                start_date=sdate,
                end_date=edate,
            )
            self._course_report_data = data
            curr = get_setting("currency_symbol", "₹")
            self.crs_table.set_rows(
                [
                    (
                        c["course_id"],
                        [
                            c["course_code"],
                            c["course_name"],
                            f"{c['total_students']} ({c['active_students']})",
                            c["collection_titles"],
                            c["total_borrowed"],
                            c["returned"],
                            c["currently_issued"],
                            c["overdue"],
                            format_currency(c["fine_assessed"], curr),
                            format_currency(c["fine_unpaid"], curr),
                        ],
                    )
                    for c in data["course_summaries"]
                ]
            )
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _export_course(self, fmt: str) -> None:
        if not self._course_report_data:
            self._run_course_report()
        if not self._course_report_data:
            return
        curr = get_setting("currency_symbol", "₹")
        college = get_setting("college_name", "College Library")
        lib = get_setting("library_name", "Central Library")
        cols = ["Course", "Name", "Students", "Collection Titles", "Borrowed", "Returned", "Active", "Overdue", "Fine Assessed", "Fine Paid", "Fine Unpaid"]
        rows = [
            [
                c["course_code"],
                c["course_name"],
                c["total_students"],
                c["collection_titles"],
                c["total_borrowed"],
                c["returned"],
                c["currently_issued"],
                c["overdue"],
                f"{curr}{c['fine_assessed']:.2f}",
                f"{curr}{c['fine_paid']:.2f}",
                f"{curr}{c['fine_unpaid']:.2f}",
            ]
            for c in self._course_report_data["course_summaries"]
        ]
        ext = ".xlsx" if fmt == "excel" else ".pdf"
        out = filedialog.asksaveasfilename(defaultextension=ext, initialfile=f"Course_Report_{date.today().isoformat()}{ext}")
        if not out:
            return
        if fmt == "excel":
            p = export_tabular_excel(out, sheet_name="Course Report", college_name=college, report_title=f"Course-Wise Library Report ({self.crs_var.get()})", columns=cols, rows=rows)
        else:
            p = export_tabular_pdf(out, college_name=college, library_name=lib, report_title=f"Course-Wise Library Report ({self.crs_var.get()})", columns=cols, rows=rows, academic_year=self.crs_ay_var.get(), landscape_mode=True)
        self.toast.show(f"Exported {p.name}", "success")

    # =========================================================================
    # TAB 3: CENTRAL REPORTS & ANALYTICS
    # =========================================================================
    def _build_central_tab(self, parent) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        flt = Card(parent)
        flt.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        r = ctk.CTkFrame(flt, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)

        rep_types = [
            "Daily Issue Report",
            "Daily Return Report",
            "Monthly Circulation Report",
            "Annual Circulation Report",
            "Overdue Books Report",
            "Fine Collection Report",
            "Most Borrowed Books",
            "Least Borrowed Books",
            "Inventory Report",
            "Acquisitions Report",
        ]
        self.cen_type_var = ctk.StringVar(value=rep_types[0])
        ctk.CTkOptionMenu(r, values=rep_types, variable=self.cen_type_var, width=215, height=32).pack(side="left", padx=(0, 6))

        self.cen_from = ctk.CTkEntry(r, width=105, height=32)
        self.cen_from.insert(0, (date.today() - timedelta(days=30)).isoformat())
        self.cen_from.pack(side="left", padx=4)
        self.cen_to = ctk.CTkEntry(r, width=105, height=32)
        self.cen_to.insert(0, date.today().isoformat())
        self.cen_to.pack(side="left", padx=4)

        ctk.CTkButton(r, text="Generate", width=95, height=32, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._run_central_report).pack(side="left", padx=6)
        ctk.CTkButton(r, text="Export PDF", width=95, height=32, fg_color=theme.BLUE, text_color="#FFFFFF", command=lambda: self._export_central("pdf")).pack(side="right", padx=4)
        ctk.CTkButton(r, text="Export Excel", width=100, height=32, fg_color=theme.TEAL, text_color="#FFFFFF", command=lambda: self._export_central("excel")).pack(side="right", padx=4)
        ctk.CTkButton(r, text="Print PDF", width=90, height=32, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._print_central).pack(side="right", padx=4)

        self.cen_host = ctk.CTkFrame(parent, fg_color="transparent")
        self.cen_host.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.cen_host.grid_rowconfigure(0, weight=1)
        self.cen_host.grid_columnconfigure(0, weight=1)
        self.cen_table: Optional[SortableTable] = None

    def _run_central_report(self) -> None:
        try:
            sdate = parse_date_flexible(self.cen_from.get(), "From Date")
            edate = parse_date_flexible(self.cen_to.get(), "To Date")
            rep = generate_central_report(self.cen_type_var.get(), start_date=sdate, end_date=edate)
            self._central_report_data = rep

            for w in self.cen_host.winfo_children():
                w.destroy()
            cols = [(f"c{i}", col, 120) for i, col in enumerate(rep["columns"])]
            self.cen_table = SortableTable(self.cen_host, columns=cols, empty_message="No records for the selected report & period.")
            self.cen_table.grid(row=0, column=0, sticky="nsew")
            rows = [(idx, r) for idx, r in enumerate(rep["rows"])]
            if rep.get("totals"):
                rows.append(("TOTAL", rep["totals"]))
            self.cen_table.set_rows(rows)
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _export_central(self, fmt: str) -> None:
        if not self._central_report_data:
            self._run_central_report()
        if not self._central_report_data:
            return
        ext = ".xlsx" if fmt == "excel" else ".pdf"
        out = filedialog.asksaveasfilename(defaultextension=ext, initialfile=f"LibraryPro_Report_{date.today().isoformat()}{ext}")
        if not out:
            return
        p = export_central_report_file(
            self._central_report_data,
            out,
            fmt=fmt,
            date_range_label=f"{self.cen_from.get()} to {self.cen_to.get()}",
        )
        self.toast.show(f"Exported {p.name}", "success")

    def _print_central(self) -> None:
        if not self._central_report_data:
            self._run_central_report()
        if not self._central_report_data:
            return
        out = get_app_data_dir() / "exports" / f"Print_Central_{date.today().isoformat()}.pdf"
        p = export_central_report_file(self._central_report_data, out, fmt="pdf", date_range_label=f"{self.cen_from.get()} to {self.cen_to.get()}")
        try:
            os.startfile(str(p))
        except Exception:
            self.toast.show(f"PDF ready: {p}", "info")

    def refresh(self) -> None:
        self.stu_table.apply_theme()
        self.crs_table.apply_theme()
        if self.cen_table:
            self.cen_table.apply_theme()
