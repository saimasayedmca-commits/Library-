"""
Course, Department, Semester, and Borrowing Rules Management Screen.
"""
from __future__ import annotations

from typing import Optional

import customtkinter as ctk

from services.course_service import (
    create_course,
    create_department,
    get_course,
    get_course_statistics,
    list_courses,
    list_departments,
    toggle_course_active,
    update_course,
    update_department,
)
from services.settings_service import get_setting
from ui import theme
from ui.components import Card, PageHeader, SortableTable, ask_confirm
from utils.security import UserSession


class CoursesView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.selected_course_id: Optional[int] = None

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Courses & Departments", "Manage academic programs, semesters, and course-specific borrowing policies")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkButton(
            hdr.actions_frame,
            text="+ Add Department",
            height=36,
            fg_color=theme.BG_SURFACE,
            border_width=1,
            border_color=theme.BORDER_STRONG,
            text_color=theme.TEXT_PRIMARY,
            hover_color=theme.BG_SUBTLE,
            command=self._open_add_dept,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            hdr.actions_frame,
            text="+ Add Course",
            height=36,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(13, "bold"),
            command=lambda: self._open_course_dialog(None),
        ).pack(side="left")

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=theme.BG_SURFACE,
            segmented_button_fg_color=theme.BG_SUBTLE,
            segmented_button_selected_color=theme.PRIMARY,
            segmented_button_selected_hover_color=theme.PRIMARY_HOVER,
        )
        self.tabs.grid(row=1, column=0, sticky="nsew")
        t_courses = self.tabs.add("Courses & Borrowing Rules")
        t_depts = self.tabs.add("Departments")

        # --- Courses Tab ---
        t_courses.grid_rowconfigure(1, weight=1)
        t_courses.grid_columnconfigure(0, weight=1)

        c_bar = ctk.CTkFrame(t_courses, fg_color="transparent")
        c_bar.grid(row=0, column=0, sticky="ew", padx=8, pady=6)
        ctk.CTkLabel(c_bar, text="Double-click a course to edit borrowing limits, semesters, or fine rate.", font=theme.font(12), text_color=theme.TEXT_SECONDARY).pack(side="left")

        btn_box = ctk.CTkFrame(c_bar, fg_color="transparent")
        btn_box.pack(side="right")
        self.edit_btn = ctk.CTkButton(btn_box, text="Edit Selected", width=110, height=32, state="disabled", fg_color=theme.BLUE, text_color="#FFFFFF", command=self._edit_selected)
        self.edit_btn.pack(side="left", padx=4)
        self.toggle_btn = ctk.CTkButton(btn_box, text="Toggle Active", width=110, height=32, state="disabled", fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._toggle_selected)
        self.toggle_btn.pack(side="left", padx=4)

        self.course_table = SortableTable(
            t_courses,
            columns=[
                ("code", "Code", 85),
                ("name", "Course Name", 230),
                ("dept", "Department", 160),
                ("students", "Active Students", 105),
                ("books", "Collection Titles", 110),
                ("issues", "Active Issues", 95),
                ("rules", "Max Books / Days / Fine", 165),
                ("status", "Status", 80),
            ],
            on_select=self._on_course_select,
            on_double_click=lambda cid: self._open_course_dialog(cid),
            empty_message="No courses configured yet.",
        )
        self.course_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        # --- Departments Tab ---
        t_depts.grid_rowconfigure(0, weight=1)
        t_depts.grid_columnconfigure(0, weight=1)
        self.dept_table = SortableTable(
            t_depts,
            columns=[
                ("code", "Code", 100),
                ("name", "Department Name", 240),
                ("desc", "Description", 340),
                ("status", "Status", 90),
            ],
            on_double_click=self._open_edit_dept,
            empty_message="No departments configured.",
        )
        self.dept_table.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        self.refresh()

    def refresh(self) -> None:
        curr = get_setting("currency_symbol", "₹")
        stats = get_course_statistics()
        rows = []
        for s in stats:
            rules = f"{s['max_books_allowed']} bks / {s['loan_period_days']}d / {curr}{s['fine_per_day']:.2f}"
            rows.append(
                (
                    s["course_id"],
                    [
                        s["code"],
                        s["name"],
                        s["department"],
                        s["active_students"],
                        s["collection_titles"],
                        s["active_issues"],
                        rules,
                        "Active" if s["is_active"] else "Inactive",
                    ],
                )
            )
        self.course_table.set_rows(rows)
        self.course_table.apply_theme()

        depts = list_departments()
        self.dept_table.set_rows(
            [
                (d.id, [d.code, d.name, d.description or "—", "Active" if d.is_active else "Inactive"])
                for d in depts
            ]
        )
        self.dept_table.apply_theme()

    def _on_course_select(self, course_id: Optional[int]) -> None:
        self.selected_course_id = course_id
        state = "normal" if course_id else "disabled"
        self.edit_btn.configure(state=state)
        self.toggle_btn.configure(state=state)

    def _edit_selected(self) -> None:
        if self.selected_course_id:
            self._open_course_dialog(self.selected_course_id)

    def _toggle_selected(self) -> None:
        if not self.selected_course_id:
            return
        course = get_course(self.selected_course_id)
        if not course:
            return
        new_state = not course.is_active
        action = "Activate" if new_state else "Deactivate"
        if not ask_confirm(self.winfo_toplevel(), f"{action} Course", f"{action} course '{course.code} — {course.name}'?"):
            return
        try:
            toggle_course_active(self.user_session, course.id, new_state)
            self.toast.show(f"Course {course.code} marked {'Active' if new_state else 'Inactive'}.", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _open_course_dialog(self, course_id: Optional[int]) -> None:
        CourseDialog(self.winfo_toplevel(), user_session=self.user_session, course_id=course_id, on_saved=self.refresh, toast=self.toast)

    def _open_add_dept(self) -> None:
        DepartmentDialog(self.winfo_toplevel(), user_session=self.user_session, dept=None, on_saved=self.refresh, toast=self.toast)

    def _open_edit_dept(self, dept_id: int) -> None:
        depts = {d.id: d for d in list_departments()}
        if dept_id in depts:
            DepartmentDialog(self.winfo_toplevel(), user_session=self.user_session, dept=depts[dept_id], on_saved=self.refresh, toast=self.toast)


class CourseDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, course_id: Optional[int], on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.course_id = course_id
        self.on_saved = on_saved
        self.toast = toast

        self.title("Edit Course" if course_id else "Add New Course")
        self.geometry("500x540")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        course = get_course(course_id) if course_id else None
        depts = list_departments()
        self.dept_map = {f"{d.code} — {d.name}": d.id for d in depts}
        dept_labels = list(self.dept_map.keys()) or ["(None)"]

        ctk.CTkLabel(
            self, text="Edit Course & Borrowing Rules" if course else "Create Academic Course", font=theme.font(18, "bold"), text_color=theme.TEXT_PRIMARY
        ).pack(anchor="w", padx=22, pady=(16, 10))

        form = ctk.CTkScrollableFrame(self, fg_color="transparent", height=380)
        form.pack(fill="both", expand=True, padx=18)
        form.grid_columnconfigure(1, weight=1)

        def _entry(row: int, label: str, val: str = "", disabled: bool = False) -> ctk.CTkEntry:
            ctk.CTkLabel(form, text=label, font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=row, column=0, sticky="w", pady=6, padx=(4, 12))
            e = ctk.CTkEntry(form, height=34, fg_color=theme.BG_INPUT, border_color=theme.BORDER)
            e.insert(0, val)
            if disabled:
                e.configure(state="disabled")
            e.grid(row=row, column=1, sticky="ew", pady=6, padx=4)
            return e

        self.code_ent = _entry(0, "Course Code *", course.code if course else "", disabled=bool(course))
        self.name_ent = _entry(1, "Course Name *", course.name if course else "")

        ctk.CTkLabel(form, text="Department", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=2, column=0, sticky="w", pady=6, padx=(4, 12))
        self.dept_var = ctk.StringVar(value=dept_labels[0])
        if course and course.department_id:
            for lbl, did in self.dept_map.items():
                if did == course.department_id:
                    self.dept_var.set(lbl)
        ctk.CTkOptionMenu(form, values=dept_labels, variable=self.dept_var, height=34, fg_color=theme.BG_INPUT, text_color=theme.TEXT_PRIMARY, button_color=theme.BORDER_STRONG).grid(row=2, column=1, sticky="ew", pady=6, padx=4)

        self.dur_ent = _entry(3, "Duration (Years) *", str(course.duration_years if course else 3))
        self.sem_ent = _entry(4, "Total Semesters *", str(course.total_semesters if course else 6))
        self.max_b_ent = _entry(5, "Max Books Allowed *", str(course.max_books_allowed if course else 3))
        self.days_ent = _entry(6, "Loan Period (Days) *", str(course.loan_period_days if course else 14))
        self.ren_ent = _entry(7, "Max Renewals *", str(course.max_renewals if course else 1))
        self.fine_ent = _entry(8, "Fine Per Overdue Day *", str(course.fine_per_day if course else "2.00"))
        self.res_ent = _entry(9, "Reservation Limit *", str(course.reservation_limit if course else 2))

        self.active_var = ctk.BooleanVar(value=course.is_active if course else True)
        ctk.CTkCheckBox(form, text="Course is Active", variable=self.active_var, font=theme.font(12, "bold")).grid(row=10, column=1, sticky="w", pady=8, padx=4)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED)
        self.err_lbl.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=14)
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save Course", width=130, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        try:
            dept_id = self.dept_map.get(self.dept_var.get())
            if self.course_id:
                update_course(
                    self.user_session,
                    self.course_id,
                    name=self.name_ent.get(),
                    department_id=dept_id,
                    duration_years=self.dur_ent.get(),
                    total_semesters=self.sem_ent.get(),
                    max_books_allowed=self.max_b_ent.get(),
                    loan_period_days=self.days_ent.get(),
                    max_renewals=self.ren_ent.get(),
                    fine_per_day=self.fine_ent.get(),
                    reservation_limit=self.res_ent.get(),
                    is_active=self.active_var.get(),
                )
                self.toast.show("Course updated successfully.", "success")
            else:
                create_course(
                    self.user_session,
                    code=self.code_ent.get(),
                    name=self.name_ent.get(),
                    department_id=dept_id,
                    duration_years=self.dur_ent.get(),
                    total_semesters=self.sem_ent.get(),
                    max_books_allowed=self.max_b_ent.get(),
                    loan_period_days=self.days_ent.get(),
                    max_renewals=self.ren_ent.get(),
                    fine_per_day=self.fine_ent.get(),
                    reservation_limit=self.res_ent.get(),
                )
                self.toast.show("Course created successfully.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))


class DepartmentDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, dept, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.dept = dept
        self.on_saved = on_saved
        self.toast = toast

        self.title("Edit Department" if dept else "Add Department")
        self.geometry("420x300")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Department Details", font=theme.font(17, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=22, pady=(16, 10))
        self.code_ent = ctk.CTkEntry(self, height=34, placeholder_text="Department Code (e.g. CS)")
        self.code_ent.pack(fill="x", padx=22, pady=6)
        self.name_ent = ctk.CTkEntry(self, height=34, placeholder_text="Department Name")
        self.name_ent.pack(fill="x", padx=22, pady=6)
        self.desc_ent = ctk.CTkEntry(self, height=34, placeholder_text="Description (optional)")
        self.desc_ent.pack(fill="x", padx=22, pady=6)

        self.active_var = ctk.BooleanVar(value=dept.is_active if dept else True)
        if dept:
            self.code_ent.insert(0, dept.code)
            self.code_ent.configure(state="disabled")
            self.name_ent.insert(0, dept.name)
            if dept.description:
                self.desc_ent.insert(0, dept.description)
            ctk.CTkCheckBox(self, text="Active", variable=self.active_var).pack(anchor="w", padx=22, pady=4)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED)
        self.err_lbl.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=14, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save", width=110, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        try:
            if self.dept:
                update_department(self.user_session, self.dept.id, self.name_ent.get(), self.desc_ent.get(), self.active_var.get())
                self.toast.show("Department updated.", "success")
            else:
                create_department(self.user_session, self.code_ent.get(), self.name_ent.get(), self.desc_ent.get())
                self.toast.show("Department created.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))
