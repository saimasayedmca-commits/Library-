"""
Student & Member Management Screen with USB Barcode Registration/Lookup,
Course/Semester/Academic Year filtering, Excel Import/Export, and ID Card PDF Printing.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from tkinter import filedialog
from typing import Dict, List, Optional

import customtkinter as ctk

from config import get_app_data_dir
from services.barcode_service import generate_student_id_card_pdf, generate_unique_barcode
from services.course_service import list_courses, list_semesters
from services.settings_service import get_setting, list_academic_years
from services.student_service import (
    create_student,
    deactivate_student,
    delete_student_safely,
    export_students_to_excel,
    get_student_detail,
    import_students_from_excel,
    list_memberships,
    lookup_student_by_barcode,
    search_students,
    update_student,
)
from ui import theme
from ui.components import Card, PageHeader, SortableTable, ask_confirm
from utils.security import UserSession


class StudentsView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast, open_add: bool = False):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.selected_student_pk: Optional[int] = None
        self._current_students = []

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Students & Members", "Register students, scan college ID barcodes, print library cards, and manage memberships")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        ctk.CTkButton(hdr.actions_frame, text="Import Excel", height=36, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, hover_color=theme.BG_SUBTLE, command=self._import_excel).pack(side="left", padx=4)
        ctk.CTkButton(hdr.actions_frame, text="Export Excel", height=36, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, hover_color=theme.BG_SUBTLE, command=self._export_excel).pack(side="left", padx=4)
        ctk.CTkButton(hdr.actions_frame, text="+ Add / Scan Student", height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=lambda: self.open_student_dialog(None)).pack(side="left", padx=(6, 0))

        # Filter & Search Toolbar
        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        bar_in = ctk.CTkFrame(bar, fg_color="transparent")
        bar_in.pack(fill="x", padx=12, pady=10)

        self.search_ent = ctk.CTkEntry(bar_in, width=260, height=34, placeholder_text="Search name, Student ID, Roll No, or scan Barcode...", fg_color=theme.BG_INPUT)
        self.search_ent.pack(side="left", padx=(0, 8))
        self.search_ent.bind("<Return>", lambda _e: self.refresh())

        courses = list_courses()
        self.course_map: Dict[str, Optional[int]] = {"All Courses": None}
        for c in courses:
            self.course_map[f"{c.code} — {c.name}"] = c.id
        self.course_var = ctk.StringVar(value="All Courses")
        ctk.CTkOptionMenu(bar_in, values=list(self.course_map.keys()), variable=self.course_var, width=160, height=34, command=self._on_course_filter_change).pack(side="left", padx=4)

        self.sem_map: Dict[str, Optional[int]] = {"All Semesters": None}
        self.sem_var = ctk.StringVar(value="All Semesters")
        self.sem_menu = ctk.CTkOptionMenu(bar_in, values=["All Semesters"], variable=self.sem_var, width=130, height=34, command=lambda _v: self.refresh())
        self.sem_menu.pack(side="left", padx=4)

        years = list_academic_years()
        self.year_map: Dict[str, Optional[int]] = {"All Academic Years": None}
        for y in years:
            self.year_map[y.year_label] = y.id
        self.year_var = ctk.StringVar(value="All Academic Years")
        ctk.CTkOptionMenu(bar_in, values=list(self.year_map.keys()), variable=self.year_var, width=140, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)

        self.status_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(bar_in, values=["All", "Active", "Suspended", "Expired", "Deactivated"], variable=self.status_var, width=115, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)

        ctk.CTkButton(bar_in, text="Search", width=80, height=34, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self.refresh).pack(side="left", padx=6)

        # Action strip for selected student
        act_strip = ctk.CTkFrame(bar, fg_color="transparent")
        act_strip.pack(fill="x", padx=12, pady=(0, 10))
        self.count_lbl = ctk.CTkLabel(act_strip, text="0 members", font=theme.font(12), text_color=theme.TEXT_SECONDARY)
        self.count_lbl.pack(side="left")

        self.del_btn = ctk.CTkButton(act_strip, text="Delete", width=80, height=30, state="disabled", fg_color=theme.RED_SOFT, text_color=theme.RED, hover_color=theme.BORDER, command=self._delete_selected)
        self.del_btn.pack(side="right", padx=4)
        self.deact_btn = ctk.CTkButton(act_strip, text="Deactivate", width=95, height=30, state="disabled", fg_color=theme.AMBER_SOFT, text_color=theme.AMBER, hover_color=theme.BORDER, command=self._deactivate_selected)
        self.deact_btn.pack(side="right", padx=4)
        self.card_btn = ctk.CTkButton(act_strip, text="Print ID Card", width=110, height=30, state="disabled", fg_color=theme.TEAL, text_color="#FFFFFF", command=self._print_id_card)
        self.card_btn.pack(side="right", padx=4)
        self.edit_btn = ctk.CTkButton(act_strip, text="Edit Member", width=105, height=30, state="disabled", fg_color=theme.BLUE, text_color="#FFFFFF", command=self._edit_selected)
        self.edit_btn.pack(side="right", padx=4)

        self.table = SortableTable(
            self,
            columns=[
                ("sid", "Student ID", 105),
                ("roll", "Roll No", 95),
                ("name", "Full Name", 180),
                ("course", "Course", 80),
                ("sem", "Semester", 95),
                ("ay", "Acad. Year", 85),
                ("barcode", "Barcode", 125),
                ("phone", "Phone", 110),
                ("status", "Status", 85),
            ],
            on_select=self._on_select,
            on_double_click=lambda pk: self.open_student_dialog(pk),
            empty_message="No students match your search/filters. Click '+ Add / Scan Student' to register.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")

        self.refresh()
        if open_add:
            self.after(120, lambda: self.open_student_dialog(None))

    def _on_course_filter_change(self, _val: str) -> None:
        cid = self.course_map.get(self.course_var.get())
        self.sem_map = {"All Semesters": None}
        if cid:
            for s in list_semesters(cid):
                self.sem_map[s.name] = s.id
        self.sem_menu.configure(values=list(self.sem_map.keys()))
        self.sem_var.set("All Semesters")
        self.refresh()

    def refresh(self) -> None:
        students = search_students(
            query=self.search_ent.get(),
            course_id=self.course_map.get(self.course_var.get()),
            semester_id=self.sem_map.get(self.sem_var.get()),
            academic_year_id=self.year_map.get(self.year_var.get()),
            status=self.status_var.get(),
        )
        self._current_students = students
        self.count_lbl.configure(text=f"Showing {len(students)} member(s)")
        rows = [
            (
                s.id,
                [
                    s.student_id,
                    s.roll_number,
                    s.full_name,
                    s.course.code if s.course else "—",
                    s.semester.name if s.semester else "—",
                    s.academic_year.year_label if s.academic_year else "—",
                    s.barcode,
                    s.phone or "—",
                    s.membership_status,
                ],
            )
            for s in students
        ]
        self.table.set_rows(rows)
        self.table.apply_theme()

    def _on_select(self, pk: Optional[int]) -> None:
        self.selected_student_pk = pk
        st = "normal" if pk else "disabled"
        for b in (self.edit_btn, self.card_btn, self.deact_btn, self.del_btn):
            b.configure(state=st)

    def _edit_selected(self) -> None:
        if self.selected_student_pk:
            self.open_student_dialog(self.selected_student_pk)

    def open_student_dialog(self, student_pk: Optional[int]) -> None:
        StudentDialog(self.winfo_toplevel(), user_session=self.user_session, student_pk=student_pk, on_saved=self.refresh, toast=self.toast)

    def _deactivate_selected(self) -> None:
        if not self.selected_student_pk:
            return
        stu = get_student_detail(self.selected_student_pk)
        if not stu:
            return
        if not ask_confirm(self.winfo_toplevel(), "Deactivate Membership", f"Deactivate membership for {stu.full_name} ({stu.student_id})?", confirm_text="Deactivate", danger=True):
            return
        try:
            deactivate_student(self.user_session, stu.id)
            self.toast.show(f"{stu.full_name} deactivated.", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _delete_selected(self) -> None:
        if not self.selected_student_pk:
            return
        stu = get_student_detail(self.selected_student_pk)
        if not stu:
            return
        if not ask_confirm(
            self.winfo_toplevel(),
            "Delete Student Record",
            f"Permanently delete {stu.full_name} ({stu.student_id})?\nStudents with active loans or borrowing history cannot be deleted.",
            confirm_text="Delete",
            danger=True,
        ):
            return
        try:
            delete_student_safely(self.user_session, stu.id)
            self.toast.show("Student record deleted.", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _print_id_card(self) -> None:
        if not self.selected_student_pk:
            return
        stu = get_student_detail(self.selected_student_pk)
        if not stu:
            return
        out = filedialog.asksaveasfilename(
            title="Save Library ID Card PDF",
            defaultextension=".pdf",
            initialfile=f"ID_Card_{stu.student_id}.pdf",
            filetypes=[("PDF files", "*.pdf")],
        )
        if not out:
            return
        try:
            path = generate_student_id_card_pdf(
                out,
                student_id=stu.student_id,
                roll_number=stu.roll_number,
                full_name=stu.full_name,
                course_name=stu.course.code if stu.course else "—",
                semester_name=stu.semester.name if stu.semester else "—",
                academic_year=stu.academic_year.year_label if stu.academic_year else "—",
                barcode_value=stu.barcode,
                photo_path=stu.photo_path,
            )
            self.toast.show(f"Library ID card saved to {path.name}", "success")
            try:
                os.startfile(str(path))
            except Exception:
                pass
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _import_excel(self) -> None:
        fpath = filedialog.askopenfilename(title="Select Student Excel File", filetypes=[("Excel files", "*.xlsx *.xlsm")])
        if not fpath:
            return
        try:
            count, errs = import_students_from_excel(self.user_session, fpath)
            msg = f"Imported {count} student(s)."
            if errs:
                msg += f" {len(errs)} row(s) skipped: {errs[0]}"
                self.toast.show(msg, "warning")
            else:
                self.toast.show(msg, "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _export_excel(self) -> None:
        out = filedialog.asksaveasfilename(
            title="Export Students to Excel",
            defaultextension=".xlsx",
            initialfile=f"LibraryPro_Students_{date.today().isoformat()}.xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
        )
        if not out:
            return
        try:
            path = export_students_to_excel(out, self._current_students)
            self.toast.show(f"Exported {len(self._current_students)} records to {path.name}.", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")


class StudentDialog(ctk.CTkToplevel):
    """
    Add/Edit Student Modal featuring live College Barcode Scan & Lookup:
    - Scanning an existing barcode displays the registered student and switches to Edit mode.
    - Scanning an unregistered barcode shows 'Student not found' and preserves the barcode for registration.
    """

    def __init__(self, parent, *, user_session: UserSession, student_pk: Optional[int], on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.student_pk = student_pk
        self.on_saved = on_saved
        self.toast = toast
        self.photo_path: Optional[str] = None

        self.title("Edit Student" if student_pk else "Register / Lookup Student")
        self.geometry("620x670")
        self.resizable(False, True)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        # Top Barcode Scanner Lookup Box
        scan_box = ctk.CTkFrame(self, fg_color=theme.BG_SUBTLE, corner_radius=10, border_width=1, border_color=theme.BORDER)
        scan_box.pack(fill="x", padx=20, pady=(16, 8))
        ctk.CTkLabel(scan_box, text="College ID Barcode Scan / Lookup (USB Scanner Ready)", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=12, pady=(8, 4))
        s_row = ctk.CTkFrame(scan_box, fg_color="transparent")
        s_row.pack(fill="x", padx=12, pady=(0, 6))
        self.scan_ent = ctk.CTkEntry(s_row, height=34, placeholder_text="Scan or type college student barcode and press Enter...", fg_color=theme.BG_SURFACE)
        self.scan_ent.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.scan_ent.bind("<Return>", lambda _e: self._lookup_barcode())
        ctk.CTkButton(s_row, text="Lookup", width=85, height=34, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._lookup_barcode).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row, text="Auto-Gen", width=85, height=34, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, command=self._gen_barcode).pack(side="left")

        self.scan_status = ctk.CTkLabel(scan_box, text="Scan an existing ID card to check if already registered, or leave blank to auto-generate.", font=theme.font(11), text_color=theme.TEXT_SECONDARY)
        self.scan_status.pack(anchor="w", padx=12, pady=(0, 8))

        # Main Form
        self.form = ctk.CTkScrollableFrame(self, fg_color="transparent", height=430)
        self.form.pack(fill="both", expand=True, padx=16)
        self.form.grid_columnconfigure(1, weight=1)

        courses = list_courses(active_only=True) or list_courses()
        self.course_map = {f"{c.code} — {c.name}": c.id for c in courses}
        years = list_academic_years()
        self.year_map = {y.year_label: y.id for y in years}
        memberships = list_memberships()
        self.mem_map = {m.name: m.id for m in memberships}

        def _entry(row: int, label: str, placeholder: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(self.form, text=label, font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=row, column=0, sticky="w", pady=5, padx=(4, 12))
            e = ctk.CTkEntry(self.form, height=34, placeholder_text=placeholder, fg_color=theme.BG_INPUT, border_color=theme.BORDER)
            e.grid(row=row, column=1, sticky="ew", pady=5, padx=4)
            return e

        self.sid_ent = _entry(0, "Student ID *", "e.g., STU2026001")
        self.roll_ent = _entry(1, "Roll Number *", "e.g., 26MCA01")
        self.name_ent = _entry(2, "Full Name *", "Full legal name")

        ctk.CTkLabel(self.form, text="Course *", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=3, column=0, sticky="w", pady=5, padx=(4, 12))
        self.course_var = ctk.StringVar(value=next(iter(self.course_map.keys()), ""))
        ctk.CTkOptionMenu(self.form, values=list(self.course_map.keys()), variable=self.course_var, height=34, command=self._reload_semesters).grid(row=3, column=1, sticky="ew", pady=5, padx=4)

        ctk.CTkLabel(self.form, text="Semester", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=4, column=0, sticky="w", pady=5, padx=(4, 12))
        self.sem_map: Dict[str, Optional[int]] = {}
        self.sem_var = ctk.StringVar(value="")
        self.sem_menu = ctk.CTkOptionMenu(self.form, values=["—"], variable=self.sem_var, height=34)
        self.sem_menu.grid(row=4, column=1, sticky="ew", pady=5, padx=4)

        ctk.CTkLabel(self.form, text="Academic Year *", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=5, column=0, sticky="w", pady=5, padx=(4, 12))
        self.year_var = ctk.StringVar(value=next(iter(self.year_map.keys()), ""))
        ctk.CTkOptionMenu(self.form, values=list(self.year_map.keys()), variable=self.year_var, height=34).grid(row=5, column=1, sticky="ew", pady=5, padx=4)

        ctk.CTkLabel(self.form, text="Membership Type *", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=6, column=0, sticky="w", pady=5, padx=(4, 12))
        self.mem_var = ctk.StringVar(value=next(iter(self.mem_map.keys()), ""))
        ctk.CTkOptionMenu(self.form, values=list(self.mem_map.keys()), variable=self.mem_var, height=34).grid(row=6, column=1, sticky="ew", pady=5, padx=4)

        self.adm_ent = _entry(7, "Admission Year *", str(date.today().year))
        self.email_ent = _entry(8, "Email Address", "student@college.edu")
        self.phone_ent = _entry(9, "Phone Number", "10-digit mobile")
        self.addr_ent = _entry(10, "Address (Optional)", "City / Street")
        self.bc_ent = _entry(11, "Assigned Barcode", "Auto-generated if blank")

        ctk.CTkLabel(self.form, text="Membership Status", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=12, column=0, sticky="w", pady=5, padx=(4, 12))
        self.status_var = ctk.StringVar(value="Active")
        ctk.CTkOptionMenu(self.form, values=["Active", "Suspended", "Expired", "Deactivated"], variable=self.status_var, height=34).grid(row=12, column=1, sticky="ew", pady=5, padx=4)

        ctk.CTkLabel(self.form, text="Photo (Optional)", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=13, column=0, sticky="w", pady=5, padx=(4, 12))
        p_row = ctk.CTkFrame(self.form, fg_color="transparent")
        p_row.grid(row=13, column=1, sticky="ew", pady=5, padx=4)
        self.photo_lbl = ctk.CTkLabel(p_row, text="No photo selected", font=theme.font(11), text_color=theme.TEXT_SECONDARY)
        self.photo_lbl.pack(side="left")
        ctk.CTkButton(p_row, text="Choose Image", width=110, height=30, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._choose_photo).pack(side="right")

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED, wraplength=560)
        self.err_lbl.pack(anchor="w", padx=20, pady=(4, 0))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=12)
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save Student", width=140, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=self._save).pack(side="right")

        self._reload_semesters(self.course_var.get())
        if student_pk:
            stu = get_student_detail(student_pk)
            if stu:
                self._populate_from_student(stu)
        else:
            self.after(100, self.scan_ent.focus_set)

    def _reload_semesters(self, course_lbl: str) -> None:
        cid = self.course_map.get(course_lbl)
        self.sem_map = {}
        if cid:
            for s in list_semesters(cid):
                self.sem_map[s.name] = s.id
        vals = list(self.sem_map.keys()) or ["—"]
        self.sem_menu.configure(values=vals)
        self.sem_var.set(vals[0])

    def _populate_from_student(self, stu) -> None:
        self.student_pk = stu.id
        self.title(f"Edit Student — {stu.full_name}")
        for ent, val in [
            (self.sid_ent, stu.student_id),
            (self.roll_ent, stu.roll_number),
            (self.name_ent, stu.full_name),
            (self.adm_ent, str(stu.admission_year)),
            (self.email_ent, stu.email or ""),
            (self.phone_ent, stu.phone or ""),
            (self.addr_ent, stu.address or ""),
            (self.bc_ent, stu.barcode),
        ]:
            ent.delete(0, "end")
            ent.insert(0, val)

        if stu.course:
            for lbl, cid in self.course_map.items():
                if cid == stu.course_id:
                    self.course_var.set(lbl)
                    self._reload_semesters(lbl)
                    break
        if stu.semester and stu.semester.name in self.sem_map:
            self.sem_var.set(stu.semester.name)
        if stu.academic_year and stu.academic_year.year_label in self.year_map:
            self.year_var.set(stu.academic_year.year_label)
        if stu.membership and stu.membership.name in self.mem_map:
            self.mem_var.set(stu.membership.name)
        self.status_var.set(stu.membership_status)
        if stu.photo_path:
            self.photo_path = stu.photo_path
            self.photo_lbl.configure(text=Path(stu.photo_path).name)

    def _lookup_barcode(self) -> None:
        val = self.scan_ent.get().strip()
        if not val:
            return
        stu = lookup_student_by_barcode(val)
        if stu:
            self._populate_from_student(stu)
            self.scan_status.configure(
                text=f"Found registered student: {stu.full_name} ({stu.student_id} • {stu.course.code if stu.course else ''}, {stu.membership_status})",
                text_color=theme.PRIMARY_TEXT,
            )
        else:
            self.scan_status.configure(
                text=f"Student not found for barcode '{val}'. Fill details below to register & assign this barcode.",
                text_color=theme.AMBER,
            )
            self.bc_ent.delete(0, "end")
            self.bc_ent.insert(0, val)

    def _gen_barcode(self) -> None:
        prefix = get_setting("barcode_prefix_student", "LPS")
        code = generate_unique_barcode(prefix)
        self.bc_ent.delete(0, "end")
        self.bc_ent.insert(0, code)
        self.scan_status.configure(text=f"Generated unique LibraryPro barcode: {code}", text_color=theme.PRIMARY_TEXT)

    def _choose_photo(self) -> None:
        f = filedialog.askopenfilename(title="Select Student Photo", filetypes=[("Image files", "*.png *.jpg *.jpeg")])
        if f:
            self.photo_path = f
            self.photo_lbl.configure(text=Path(f).name)

    def _save(self) -> None:
        self.err_lbl.configure(text="")
        try:
            course_id = self.course_map[self.course_var.get()]
            sem_id = self.sem_map.get(self.sem_var.get())
            ay_id = self.year_map.get(self.year_var.get())
            mem_id = self.mem_map[self.mem_var.get()]
            if self.student_pk:
                update_student(
                    self.user_session,
                    self.student_pk,
                    student_id=self.sid_ent.get(),
                    roll_number=self.roll_ent.get(),
                    full_name=self.name_ent.get(),
                    course_id=course_id,
                    semester_id=sem_id,
                    academic_year_id=ay_id,
                    membership_id=mem_id,
                    admission_year=self.adm_ent.get(),
                    email=self.email_ent.get(),
                    phone=self.phone_ent.get(),
                    address=self.addr_ent.get(),
                    barcode_value=self.bc_ent.get(),
                    photo_path=self.photo_path,
                    membership_status=self.status_var.get(),
                )
                self.toast.show("Student record updated.", "success")
            else:
                create_student(
                    self.user_session,
                    student_id=self.sid_ent.get(),
                    roll_number=self.roll_ent.get(),
                    full_name=self.name_ent.get(),
                    course_id=course_id,
                    semester_id=sem_id,
                    academic_year_id=ay_id,
                    membership_id=mem_id,
                    admission_year=self.adm_ent.get(),
                    email=self.email_ent.get(),
                    phone=self.phone_ent.get(),
                    address=self.addr_ent.get(),
                    barcode_value=self.bc_ent.get(),
                    photo_path=self.photo_path,
                    membership_status=self.status_var.get(),
                )
                self.toast.show("Student registered successfully.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))
