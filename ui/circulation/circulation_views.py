"""
Dedicated Circulation Screens:
1. IssueBookView
2. ReturnBookView
3. RenewBookView
4. IssueHistoryView
5. ReturnHistoryView
6. OverdueBooksView
"""
from __future__ import annotations

import os
from datetime import date, timedelta
from tkinter import filedialog
from typing import Callable, Dict, Optional

import customtkinter as ctk

from services.book_service import lookup_copy_by_barcode
from services.circulation_service import (
    _get_effective_borrowing_rules,
    check_access_policy,
    generate_issue_receipt_pdf,
    get_student_active_issues,
    issue_book,
    list_issue_history,
    list_overdue_books,
    list_return_history,
    preview_return_by_barcode,
    renew_book,
    return_book,
)
from services.course_service import list_courses
from services.email_service import enqueue_emails_for_students
from services.settings_service import get_setting, list_academic_years
from services.student_service import lookup_student_by_barcode, search_students
from ui import theme
from ui.components import Card, PageHeader, SortableTable, ask_confirm
from utils.helpers import format_currency
from utils.security import UserSession
from utils.validators import parse_date_flexible


class IssueBookView(ctk.CTkFrame):
    """Dedicated Issue Book screen with USB barcode scanning for both Student and Book Copy."""

    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self._student = None
        self._book_info = None
        self._last_issued_tx = None

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Issue Book", "Scan student ID barcode and physical book copy barcode to issue a book")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        # LEFT: Step 1 — Student Scan & Active Issues
        left = Card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_rowconfigure(3, weight=1)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left, text="1. Select / Scan Student", font=theme.font(15, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))
        s_bar = ctk.CTkFrame(left, fg_color="transparent")
        s_bar.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))
        self.stu_ent = ctk.CTkEntry(s_bar, height=36, placeholder_text="Scan Student Barcode or enter Student ID / Roll No...", fg_color=theme.BG_INPUT)
        self.stu_ent.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.stu_ent.bind("<Return>", lambda _e: self._lookup_student())
        ctk.CTkButton(s_bar, text="Lookup", width=90, height=36, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._lookup_student).pack(side="left")

        self.stu_card = ctk.CTkFrame(left, fg_color=theme.BG_SUBTLE, corner_radius=10)
        self.stu_card.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 10))
        self.stu_info_lbl = ctk.CTkLabel(
            self.stu_card,
            text="No student loaded. Scan a student library card or enter Student ID.",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            justify="left",
            wraplength=420,
        )
        self.stu_info_lbl.pack(anchor="w", padx=12, pady=10)

        ctk.CTkLabel(left, text="Currently Issued Books", font=theme.font(12, "bold"), text_color=theme.TEXT_SECONDARY).grid(row=2, column=0, sticky="sw", padx=16, pady=(0, 0))
        self.stu_issues_table = SortableTable(
            left,
            columns=[("bc", "Barcode", 110), ("title", "Book Title", 190), ("due", "Due Date", 90), ("status", "Status", 75)],
            empty_message="No currently issued books.",
            height=7,
        )
        self.stu_issues_table.grid(row=3, column=0, sticky="nsew", padx=16, pady=(6, 16))

        # RIGHT: Step 2 — Book Scan, Policy Check & Confirm Issue
        right = Card(body)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(right, text="2. Scan Physical Book Copy", font=theme.font(15, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))
        b_bar = ctk.CTkFrame(right, fg_color="transparent")
        b_bar.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))
        self.book_ent = ctk.CTkEntry(b_bar, height=36, placeholder_text="Scan Book Copy Barcode or Accession No...", fg_color=theme.BG_INPUT)
        self.book_ent.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.book_ent.bind("<Return>", lambda _e: self._lookup_book())
        ctk.CTkButton(b_bar, text="Lookup", width=90, height=36, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._lookup_book).pack(side="left")

        self.book_card = ctk.CTkFrame(right, fg_color=theme.BG_SUBTLE, corner_radius=10)
        self.book_card.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 10))
        self.book_info_lbl = ctk.CTkLabel(
            self.book_card,
            text="No book scanned yet.",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            justify="left",
            wraplength=420,
        )
        self.book_info_lbl.pack(anchor="w", padx=12, pady=10)

        # Eligibility & Dates
        opts = ctk.CTkFrame(right, fg_color="transparent")
        opts.grid(row=3, column=0, sticky="ew", padx=16, pady=6)
        opts.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(opts, text="Issue Date:", font=theme.font(12, "bold")).grid(row=0, column=0, sticky="w", pady=4, padx=(0, 10))
        self.issue_date_ent = ctk.CTkEntry(opts, height=32)
        self.issue_date_ent.insert(0, date.today().isoformat())
        self.issue_date_ent.grid(row=0, column=1, sticky="ew", pady=4)

        ctk.CTkLabel(opts, text="Due Date:", font=theme.font(12, "bold")).grid(row=1, column=0, sticky="w", pady=4, padx=(0, 10))
        self.due_date_ent = ctk.CTkEntry(opts, height=32)
        self.due_date_ent.insert(0, (date.today() + timedelta(days=14)).isoformat())
        self.due_date_ent.grid(row=1, column=1, sticky="ew", pady=4)

        ctk.CTkLabel(opts, text="Notes (Optional):", font=theme.font(12, "bold")).grid(row=2, column=0, sticky="w", pady=4, padx=(0, 10))
        self.notes_ent = ctk.CTkEntry(opts, height=32, placeholder_text="Desk remarks...")
        self.notes_ent.grid(row=2, column=1, sticky="ew", pady=4)

        self.policy_lbl = ctk.CTkLabel(right, text="", font=theme.font(12, "bold"), text_color=theme.TEXT_SECONDARY, wraplength=430, justify="left")
        self.policy_lbl.grid(row=4, column=0, sticky="w", padx=16, pady=(6, 8))

        btn_row = ctk.CTkFrame(right, fg_color="transparent")
        btn_row.grid(row=5, column=0, sticky="ew", padx=16, pady=(8, 16))
        self.issue_btn = ctk.CTkButton(
            btn_row,
            text="Confirm & Issue Book",
            height=42,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(14, "bold"),
            command=self._confirm_issue,
        )
        self.issue_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.receipt_btn = ctk.CTkButton(
            btn_row,
            text="Save Issue Receipt PDF",
            height=42,
            state="disabled",
            fg_color=theme.BG_SUBTLE,
            text_color=theme.TEXT_PRIMARY,
            command=self._save_receipt,
        )
        self.receipt_btn.pack(side="right")

        self.after(120, self.stu_ent.focus_set)

    def refresh(self) -> None:
        self.stu_issues_table.apply_theme()

    def _lookup_student(self) -> None:
        val = self.stu_ent.get().strip()
        if not val:
            return
        stu = lookup_student_by_barcode(val)
        if not stu:
            matches = search_students(query=val, limit=5)
            stu = next((m for m in matches if m.student_id.upper() == val.upper() or m.roll_number.upper() == val.upper()), matches[0] if len(matches) == 1 else None)

        if not stu:
            self._student = None
            self.stu_info_lbl.configure(text=f"Student not found for '{val}'.", text_color=theme.RED)
            self.stu_issues_table.set_rows([])
            return

        self._student = stu
        max_b, loan_days, _, fine_rate = _get_effective_borrowing_rules(stu)
        active = get_student_active_issues(stu.id)
        self.due_date_ent.delete(0, "end")
        self.due_date_ent.insert(0, (date.today() + timedelta(days=loan_days)).isoformat())

        course_name = stu.course.code if stu.course else "—"
        sem_name = stu.semester.name if stu.semester else "—"
        info = (
            f"Name: {stu.full_name}  |  ID: {stu.student_id}  |  Roll: {stu.roll_number}\n"
            f"Course: {course_name} ({sem_name})  |  Status: {stu.membership_status}\n"
            f"Active Loans: {len(active)} / {max_b} allowed  |  Loan Period: {loan_days} days"
        )
        self.stu_info_lbl.configure(
            text=info,
            text_color=theme.PRIMARY_TEXT if stu.membership_status == "Active" else theme.RED,
        )
        self.stu_issues_table.set_rows(
            [(tx.id, [tx.book_copy.barcode, tx.book_copy.book_title.title, tx.due_date.isoformat(), tx.status]) for tx in active]
        )
        self._evaluate_eligibility()
        self.book_ent.focus_set()

    def _lookup_book(self) -> None:
        val = self.book_ent.get().strip()
        if not val:
            return
        res = lookup_copy_by_barcode(val)
        if not res:
            self._book_info = None
            self.book_info_lbl.configure(text=f"Book barcode not registered: '{val}'.", text_color=theme.RED)
            self._evaluate_eligibility()
            return

        self._book_info = res
        copy = res["copy"]
        bt = res["title"]
        col = bt.course_collection.code if bt.course_collection else "General"
        pol = bt.access_policy.name if bt.access_policy else bt.access_policy_code
        info = (
            f"Title: {bt.title}\n"
            f"Author: {bt.author.name if bt.author else '—'}  |  ISBN: {bt.isbn or '—'}\n"
            f"Accession: {copy.accession_number}  |  Barcode: {copy.barcode}  |  Shelf: {copy.shelf_number or '-'}\n"
            f"Collection: {col}  |  Access Policy: {pol}  |  Status: {copy.status}"
        )
        self.book_info_lbl.configure(
            text=info,
            text_color=theme.TEXT_PRIMARY if copy.status == "Available" else theme.RED,
        )
        self._evaluate_eligibility()

    def _evaluate_eligibility(self) -> None:
        if not self._student or not self._book_info:
            self.policy_lbl.configure(text="", text_color=theme.TEXT_SECONDARY)
            return
        allowed, reason = check_access_policy(self._student, self._book_info["title"])
        if not allowed:
            self.policy_lbl.configure(text=reason, text_color=theme.RED)
        elif self._book_info["copy"].status not in ("Available", "Reserved"):
            self.policy_lbl.configure(text=f"Copy is not available (status: {self._book_info['copy'].status}).", text_color=theme.RED)
        else:
            self.policy_lbl.configure(text=f"✓ Eligible to issue ({reason})", text_color=theme.PRIMARY_TEXT)

    def _confirm_issue(self) -> None:
        try:
            s_ident = self._student.barcode if self._student else self.stu_ent.get().strip()
            b_ident = self._book_info["copy"].barcode if self._book_info else self.book_ent.get().strip()
            idate = parse_date_flexible(self.issue_date_ent.get(), "Issue Date")
            ddate = parse_date_flexible(self.due_date_ent.get(), "Due Date")

            tx = issue_book(
                self.user_session,
                student_identifier=s_ident,
                book_barcode=b_ident,
                issue_date_val=idate,
                custom_due_date=ddate,
                notes=self.notes_ent.get(),
            )
            self._last_issued_tx = tx
            self.receipt_btn.configure(state="normal")
            self.toast.show(f"Book issued! Tx: {tx.transaction_code} | Due: {tx.due_date}", "success")
            self.book_ent.delete(0, "end")
            self._book_info = None
            self.book_info_lbl.configure(text="Scan next book barcode or finish.", text_color=theme.TEXT_SECONDARY)
            self._lookup_student()
        except Exception as exc:
            self.toast.show(str(exc), "error")
            self.policy_lbl.configure(text=str(exc), text_color=theme.RED)

    def _save_receipt(self) -> None:
        if not self._last_issued_tx:
            return
        out = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            initialfile=f"Issue_Receipt_{self._last_issued_tx.transaction_code}.pdf",
            filetypes=[("PDF files", "*.pdf")],
        )
        if not out:
            return
        try:
            p = generate_issue_receipt_pdf(self._last_issued_tx, out)
            self.toast.show(f"Issue receipt saved: {p.name}", "success")
            try:
                os.startfile(str(p))
            except Exception:
                pass
        except Exception as exc:
            self.toast.show(str(exc), "error")


class ReturnBookView(ctk.CTkFrame):
    """Dedicated Return Book screen with barcode scanning and automatic overdue/fine calculation."""

    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self._preview_data = None

        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Return Book", "Scan physical book barcode to retrieve active issue, calculate overdue fines, and complete return")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        card = Card(self)
        card.grid(row=1, column=0, sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        scan_row = ctk.CTkFrame(card, fg_color="transparent")
        scan_row.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 10))
        self.bc_ent = ctk.CTkEntry(scan_row, width=360, height=38, placeholder_text="Scan Book Copy Barcode or Accession Number...", fg_color=theme.BG_INPUT)
        self.bc_ent.pack(side="left", padx=(0, 8))
        self.bc_ent.bind("<Return>", lambda _e: self._lookup_return())
        ctk.CTkButton(scan_row, text="Retrieve Issue", width=130, height=38, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._lookup_return).pack(side="left")

        self.detail_box = ctk.CTkFrame(card, fg_color=theme.BG_SUBTLE, corner_radius=10)
        self.detail_box.grid(row=1, column=0, sticky="ew", padx=20, pady=8)
        self.detail_lbl = ctk.CTkLabel(
            self.detail_box,
            text="Scan an issued book's barcode above to preview borrower details and overdue fine calculation.",
            font=theme.font(13),
            text_color=theme.TEXT_SECONDARY,
            justify="left",
            wraplength=760,
        )
        self.detail_lbl.pack(anchor="w", padx=16, pady=14)

        opts = ctk.CTkFrame(card, fg_color="transparent")
        opts.grid(row=2, column=0, sticky="ew", padx=20, pady=8)
        ctk.CTkLabel(opts, text="Return Date:", font=theme.font(12, "bold")).pack(side="left", padx=(0, 6))
        self.rdate_ent = ctk.CTkEntry(opts, width=120, height=34)
        self.rdate_ent.insert(0, date.today().isoformat())
        self.rdate_ent.pack(side="left", padx=(0, 16))

        ctk.CTkLabel(opts, text="Condition on Return:", font=theme.font(12, "bold")).pack(side="left", padx=(0, 6))
        self.cond_var = ctk.StringVar(value="Good")
        ctk.CTkOptionMenu(opts, values=["Good", "Fair", "New", "Damaged", "Lost"], variable=self.cond_var, width=120, height=34).pack(side="left", padx=(0, 16))

        ctk.CTkLabel(opts, text="Notes:", font=theme.font(12, "bold")).pack(side="left", padx=(0, 6))
        self.notes_ent = ctk.CTkEntry(opts, width=220, height=34, placeholder_text="Optional remarks...")
        self.notes_ent.pack(side="left", fill="x", expand=True)

        self.confirm_btn = ctk.CTkButton(
            card,
            text="Confirm Return & Update Availability",
            height=42,
            width=260,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(14, "bold"),
            command=self._confirm_return,
        )
        self.confirm_btn.grid(row=3, column=0, sticky="w", padx=20, pady=(10, 20))

        self.after(120, self.bc_ent.focus_set)

    def refresh(self) -> None:
        pass

    def _lookup_return(self) -> None:
        curr = get_setting("currency_symbol", "₹")
        try:
            rdate = parse_date_flexible(self.rdate_ent.get(), "Return Date")
            data = preview_return_by_barcode(self.bc_ent.get(), rdate)
            self._preview_data = data
            tx = data["issue_tx"]
            stu = data["student"]
            copy = data["copy"]
            ov_days = data["overdue_days"]
            fine = data["fine_amount"]

            txt = (
                f"Transaction: {tx.transaction_code}\n"
                f"Book: {copy.book_title.title}  (Barcode: {copy.barcode} | Acc: {copy.accession_number})\n"
                f"Student: {stu.full_name} ({stu.student_id} | {stu.course.code if stu.course else '—'})\n"
                f"Issued: {tx.issue_date}   |   Due: {tx.due_date}   |   Overdue Days: {ov_days}\n"
                f"Applicable Overdue Fine: {format_currency(fine, curr)} (@ {curr}{data['fine_per_day']:.2f}/day)"
            )
            self.detail_lbl.configure(text=txt, text_color=theme.RED if ov_days > 0 else theme.PRIMARY_TEXT)
        except Exception as exc:
            self._preview_data = None
            self.detail_lbl.configure(text=str(exc), text_color=theme.RED)

    def _confirm_return(self) -> None:
        curr = get_setting("currency_symbol", "₹")
        try:
            rdate = parse_date_flexible(self.rdate_ent.get(), "Return Date")
            ret, fine_tx, promoted_res = return_book(
                self.user_session,
                book_barcode=self.bc_ent.get(),
                return_date_val=rdate,
                condition_on_return=self.cond_var.get(),
                notes=self.notes_ent.get(),
            )
            msg = f"Book returned successfully (Overdue: {ret.overdue_days}d)."
            if fine_tx:
                msg += f" Fine assessed: {format_currency(fine_tx.amount, curr)} (unpaid until collected in Fine Management)."
            if promoted_res:
                msg += f" Reserved copy held for {promoted_res.student.full_name}!"
            self.toast.show(msg, "success")
            self.bc_ent.delete(0, "end")
            self.notes_ent.delete(0, "end")
            self.detail_lbl.configure(text=msg, text_color=theme.PRIMARY_TEXT)
        except Exception as exc:
            self.toast.show(str(exc), "error")


class RenewBookView(ctk.CTkFrame):
    """Dedicated Renew Book screen."""

    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.selected_tx_id: Optional[int] = None

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Renew Book", "Extend due dates for currently issued books within course renewal rules")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        self.search_ent = ctk.CTkEntry(r, width=280, height=34, placeholder_text="Search or scan book barcode / student...", fg_color=theme.BG_INPUT)
        self.search_ent.pack(side="left", padx=(0, 8))
        self.search_ent.bind("<Return>", lambda _e: self.refresh())
        ctk.CTkButton(r, text="Filter", width=80, height=34, fg_color=theme.BLUE, text_color="#FFFFFF", command=self.refresh).pack(side="left")

        self.renew_btn = ctk.CTkButton(r, text="Renew Selected Loan", width=165, height=34, state="disabled", fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=self._renew_selected)
        self.renew_btn.pack(side="right")

        self.table = SortableTable(
            self,
            columns=[
                ("code", "Tx Code", 130),
                ("stu", "Student", 160),
                ("course", "Course", 75),
                ("book", "Book Title", 210),
                ("bc", "Barcode", 115),
                ("due", "Current Due", 95),
                ("ren", "Renewals", 80),
                ("status", "Status", 80),
            ],
            on_select=self._on_select,
            empty_message="No active issued books available for renewal.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")
        self.refresh()

    def refresh(self) -> None:
        txs = [t for t in list_issue_history(query=self.search_ent.get()) if t.status in ("Issued", "Overdue")]
        self.table.set_rows(
            [
                (
                    t.id,
                    [
                        t.transaction_code,
                        f"{t.student.full_name} ({t.student.student_id})",
                        t.student.course.code if t.student.course else "—",
                        t.book_copy.book_title.title,
                        t.book_copy.barcode,
                        t.due_date.isoformat(),
                        t.renewal_count,
                        t.status,
                    ],
                )
                for t in txs
            ]
        )
        self.table.apply_theme()

    def _on_select(self, tx_id: Optional[int]) -> None:
        self.selected_tx_id = tx_id
        self.renew_btn.configure(state="normal" if tx_id else "disabled")

    def _renew_selected(self) -> None:
        if not self.selected_tx_id:
            return
        try:
            tx = renew_book(self.user_session, issue_transaction_id=self.selected_tx_id)
            self.toast.show(f"Renewed! New due date: {tx.due_date}", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")


class IssueHistoryView(ctk.CTkFrame):
    """Complete Issue History screen."""

    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        PageHeader(self, "Issue History", "Complete audit trail of all library book issue transactions").grid(row=0, column=0, sticky="ew", pady=(0, 12))

        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        self.q_ent = ctk.CTkEntry(r, width=260, height=34, placeholder_text="Search tx code, student, book, barcode...", fg_color=theme.BG_INPUT)
        self.q_ent.pack(side="left", padx=(0, 8))
        self.q_ent.bind("<Return>", lambda _e: self.refresh())

        self.status_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(r, values=["All", "Issued", "Overdue", "Returned"], variable=self.status_var, width=120, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)

        courses = list_courses()
        self.c_map: Dict[str, Optional[int]] = {"All Courses": None}
        for c in courses:
            self.c_map[c.code] = c.id
        self.c_var = ctk.StringVar(value="All Courses")
        ctk.CTkOptionMenu(r, values=list(self.c_map.keys()), variable=self.c_var, width=130, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)
        ctk.CTkButton(r, text="Search", width=80, height=34, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self.refresh).pack(side="left", padx=6)

        self.table = SortableTable(
            self,
            columns=[
                ("tx", "Tx Code", 135),
                ("sid", "Student ID", 95),
                ("sname", "Student Name", 150),
                ("course", "Course", 70),
                ("title", "Book Title", 190),
                ("bc", "Barcode", 110),
                ("idate", "Issue Date", 90),
                ("ddate", "Due Date", 90),
                ("rdate", "Return Date", 90),
                ("status", "Status", 80),
            ],
            empty_message="No issue transactions recorded yet.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")
        self.refresh()

    def refresh(self) -> None:
        txs = list_issue_history(
            query=self.q_ent.get(),
            status_filter=self.status_var.get(),
            course_id=self.c_map.get(self.c_var.get()),
        )
        self.table.set_rows(
            [
                (
                    t.id,
                    [
                        t.transaction_code,
                        t.student.student_id,
                        t.student.full_name,
                        t.student.course.code if t.student.course else "—",
                        t.book_copy.book_title.title,
                        t.book_copy.barcode,
                        t.issue_date.isoformat(),
                        t.due_date.isoformat(),
                        t.return_date.isoformat() if t.return_date else "—",
                        t.status,
                    ],
                )
                for t in txs
            ]
        )
        self.table.apply_theme()


class ReturnHistoryView(ctk.CTkFrame):
    """Complete Return History screen."""

    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        PageHeader(self, "Return History", "Completed book returns with overdue days and assessed fines").grid(row=0, column=0, sticky="ew", pady=(0, 12))

        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        self.q_ent = ctk.CTkEntry(r, width=280, height=34, placeholder_text="Search tx code, student, book, barcode...", fg_color=theme.BG_INPUT)
        self.q_ent.pack(side="left", padx=(0, 8))
        self.q_ent.bind("<Return>", lambda _e: self.refresh())
        ctk.CTkButton(r, text="Search", width=80, height=34, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self.refresh).pack(side="left")

        self.table = SortableTable(
            self,
            columns=[
                ("tx", "Tx Code", 135),
                ("stu", "Student", 160),
                ("course", "Course", 75),
                ("title", "Book Title", 200),
                ("bc", "Barcode", 110),
                ("rdate", "Return Date", 95),
                ("ov", "Overdue Days", 90),
                ("fine", "Fine Assessed", 95),
                ("cond", "Condition", 85),
            ],
            empty_message="No book returns recorded yet.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")
        self.refresh()

    def refresh(self) -> None:
        curr = get_setting("currency_symbol", "₹")
        rets = list_return_history(query=self.q_ent.get())
        self.table.set_rows(
            [
                (
                    r.id,
                    [
                        r.issue_transaction.transaction_code,
                        r.issue_transaction.student.full_name,
                        r.issue_transaction.student.course.code if r.issue_transaction.student.course else "—",
                        r.issue_transaction.book_copy.book_title.title,
                        r.issue_transaction.book_copy.barcode,
                        r.return_date.isoformat(),
                        r.overdue_days,
                        format_currency(r.fine_amount, curr),
                        r.condition_on_return,
                    ],
                )
                for r in rets
            ]
        )
        self.table.apply_theme()


class OverdueBooksView(ctk.CTkFrame):
    """Overdue Books monitoring & reminder queueing screen."""

    def __init__(self, master, *, user_session: UserSession, toast, on_open_return: Optional[Callable[[], None]] = None):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.on_open_return = on_open_return
        self._items = []

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Overdue Books", "Active borrowings past their due date with live fine estimates")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkButton(
            hdr.actions_frame,
            text="Queue Overdue Reminders (Email)",
            height=36,
            fg_color=theme.TEAL,
            text_color="#FFFFFF",
            command=self._queue_reminders,
        ).pack(side="left", padx=4)
        if on_open_return:
            ctk.CTkButton(
                hdr.actions_frame,
                text="Open Return Desk",
                height=36,
                fg_color=theme.PRIMARY,
                text_color="#FFFFFF",
                command=on_open_return,
            ).pack(side="left", padx=4)

        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        courses = list_courses()
        self.c_map: Dict[str, Optional[int]] = {"All Courses": None}
        for c in courses:
            self.c_map[c.code] = c.id
        self.c_var = ctk.StringVar(value="All Courses")
        ctk.CTkOptionMenu(r, values=list(self.c_map.keys()), variable=self.c_var, width=150, height=34, command=lambda _v: self.refresh()).pack(side="left")
        self.count_lbl = ctk.CTkLabel(r, text="", font=theme.font(12, "bold"), text_color=theme.RED)
        self.count_lbl.pack(side="right")

        self.table = SortableTable(
            self,
            columns=[
                ("tx", "Tx Code", 130),
                ("stu", "Student", 160),
                ("course", "Course", 70),
                ("phone", "Phone", 105),
                ("title", "Book Title", 195),
                ("bc", "Barcode", 110),
                ("due", "Due Date", 90),
                ("days", "Days Overdue", 95),
                ("est", "Est. Fine", 90),
            ],
            empty_message="No overdue books! All active loans are within their due date.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")
        self.refresh()

    def refresh(self) -> None:
        curr = get_setting("currency_symbol", "₹")
        self._items = list_overdue_books(course_id=self.c_map.get(self.c_var.get()))
        self.count_lbl.configure(text=f"{len(self._items)} overdue loan(s)")
        self.table.set_rows(
            [
                (
                    d["issue_tx"].id,
                    [
                        d["issue_tx"].transaction_code,
                        f"{d['issue_tx'].student.full_name} ({d['issue_tx'].student.student_id})",
                        d["issue_tx"].student.course.code if d["issue_tx"].student.course else "—",
                        d["issue_tx"].student.phone or "—",
                        d["issue_tx"].book_copy.book_title.title,
                        d["issue_tx"].book_copy.barcode,
                        d["issue_tx"].due_date.isoformat(),
                        d["days_overdue"],
                        format_currency(d["estimated_fine"], curr),
                    ],
                )
                for d in self._items
            ]
        )
        self.table.apply_theme()

    def _queue_reminders(self) -> None:
        if not self._items:
            self.toast.show("No overdue loans to remind.", "info")
            return
        students = list({d["issue_tx"].student.id: d["issue_tx"].student for d in self._items}.values())
        queued, skipped = enqueue_emails_for_students(
            self.user_session,
            students=students,
            email_type="Overdue Reminder",
            subject="",
            body_template="",
        )
        self.toast.show(f"Queued {queued} overdue reminder(s) in Email Center ({len(skipped)} skipped without email).", "success")
