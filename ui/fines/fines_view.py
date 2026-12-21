"""
Fine Management Screen: Unpaid/Partial/Paid tracking, full & partial payment recording,
receipt PDF generation, manual fines, admin waivers, and Excel/PDF exports.
"""
from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from tkinter import filedialog
from typing import Dict, Optional

import customtkinter as ctk

from services.fine_service import (
    create_manual_fine,
    export_fines_report,
    generate_payment_receipt_pdf,
    get_fine_summary_stats,
    list_fines,
    list_payments,
    record_fine_payment,
    waive_fine,
)
from services.settings_service import get_setting
from services.student_service import search_students
from ui import theme
from ui.components import Card, PageHeader, SortableTable, StatCard, ask_confirm
from utils.helpers import format_currency
from utils.security import UserSession


class FinesView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.selected_fine_id: Optional[int] = None
        self.selected_payment_id: Optional[int] = None
        self._fines = []
        self._payments_map = {}

        self.grid_rowconfigure(3, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Fine Management", "Track overdue fines, collect full or partial payments, issue receipts, and export fine reports")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkButton(hdr.actions_frame, text="Export PDF", height=36, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, command=lambda: self._export("pdf")).pack(side="left", padx=4)
        ctk.CTkButton(hdr.actions_frame, text="Export Excel", height=36, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, command=lambda: self._export("excel")).pack(side="left", padx=4)
        ctk.CTkButton(hdr.actions_frame, text="+ Assess Manual Fine", height=36, fg_color=theme.AMBER, text_color="#FFFFFF", command=self._open_manual_fine).pack(side="left", padx=(6, 0))

        # Summary KPI row
        kpi_row = ctk.CTkFrame(self, fg_color="transparent")
        kpi_row.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for i in range(3):
            kpi_row.grid_columnconfigure(i, weight=1, uniform="fkpi")
        self.card_assessed = StatCard(kpi_row, title="Total Assessed Fines", value="0.00", subtext="Excluding waived", icon_text="🧾", accent_bg=theme.BLUE_SOFT, accent_fg=theme.BLUE)
        self.card_assessed.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.card_collected = StatCard(kpi_row, title="Total Fine Collected", value="0.00", subtext="Recorded payments", icon_text="💵", accent_bg=theme.PRIMARY_SOFT, accent_fg=theme.PRIMARY_TEXT)
        self.card_collected.grid(row=0, column=1, sticky="nsew", padx=6)
        self.card_unpaid = StatCard(kpi_row, title="Outstanding Unpaid Balance", value="0.00", subtext="Pending collection", icon_text="⚠", accent_bg=theme.RED_SOFT, accent_fg=theme.RED)
        self.card_unpaid.grid(row=0, column=2, sticky="nsew", padx=(6, 0))

        # Toolbar
        bar = Card(self)
        bar.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        self.q_ent = ctk.CTkEntry(r, width=240, height=34, placeholder_text="Search student name, ID, barcode...", fg_color=theme.BG_INPUT)
        self.q_ent.pack(side="left", padx=(0, 8))
        self.q_ent.bind("<Return>", lambda _e: self.refresh())

        self.status_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(r, values=["All", "Unpaid", "Partial", "Paid", "Waived"], variable=self.status_var, width=120, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)
        ctk.CTkButton(r, text="Filter", width=75, height=34, fg_color=theme.BLUE, text_color="#FFFFFF", command=self.refresh).pack(side="left", padx=6)

        self.waive_btn = ctk.CTkButton(r, text="Waive Fine", width=105, height=34, state="disabled", fg_color=theme.RED_SOFT, text_color=theme.RED, command=self._waive_selected)
        self.waive_btn.pack(side="right", padx=4)
        self.pay_btn = ctk.CTkButton(r, text="Record Payment", width=135, height=34, state="disabled", fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=self._open_pay_dialog)
        self.pay_btn.pack(side="right", padx=4)

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=theme.BG_SURFACE,
            segmented_button_fg_color=theme.BG_SUBTLE,
            segmented_button_selected_color=theme.PRIMARY,
        )
        self.tabs.grid(row=3, column=0, sticky="nsew")
        t_fines = self.tabs.add("Fine Ledger")
        t_pays = self.tabs.add("Payment Receipts History")

        t_fines.grid_rowconfigure(0, weight=1)
        t_fines.grid_columnconfigure(0, weight=1)
        self.fines_table = SortableTable(
            t_fines,
            columns=[
                ("sid", "Student ID", 95),
                ("name", "Student Name", 160),
                ("course", "Course", 70),
                ("reason", "Reason", 85),
                ("amt", "Assessed", 85),
                ("paid", "Paid", 85),
                ("bal", "Balance", 85),
                ("status", "Status", 80),
                ("date", "Assessed Date", 110),
            ],
            on_select=self._on_fine_select,
            on_double_click=lambda _fid: self._open_pay_dialog(),
            empty_message="No fine records found.",
        )
        self.fines_table.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        t_pays.grid_rowconfigure(1, weight=1)
        t_pays.grid_columnconfigure(0, weight=1)
        p_bar = ctk.CTkFrame(t_pays, fg_color="transparent")
        p_bar.grid(row=0, column=0, sticky="ew", padx=8, pady=6)
        self.rcpt_btn = ctk.CTkButton(p_bar, text="Generate Payment Receipt PDF", width=210, height=32, state="disabled", fg_color=theme.TEAL, text_color="#FFFFFF", command=self._save_payment_receipt)
        self.rcpt_btn.pack(side="right")

        self.pays_table = SortableTable(
            t_pays,
            columns=[
                ("rcpt", "Receipt No", 145),
                ("sid", "Student ID", 95),
                ("name", "Student Name", 160),
                ("amt", "Amount Paid", 95),
                ("method", "Method", 95),
                ("ref", "Reference", 110),
                ("date", "Paid At", 130),
            ],
            on_select=self._on_pay_select,
            empty_message="No fine payments recorded yet.",
        )
        self.pays_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        self.refresh()

    def refresh(self) -> None:
        curr = get_setting("currency_symbol", "₹")
        stats = get_fine_summary_stats()
        self.card_assessed.update_values(format_currency(stats["total_assessed"], curr))
        self.card_collected.update_values(format_currency(stats["total_collected"], curr))
        self.card_unpaid.update_values(format_currency(stats["outstanding"], curr))

        self._fines = list_fines(status_filter=self.status_var.get(), query=self.q_ent.get())
        self.fines_table.set_rows(
            [
                (
                    f.id,
                    [
                        f.student.student_id,
                        f.student.full_name,
                        f.student.course.code if f.student.course else "—",
                        f.reason,
                        format_currency(f.amount, curr),
                        format_currency(f.paid_amount, curr),
                        format_currency(max(Decimal("0.00"), f.amount - f.paid_amount), curr) if f.status != "Waived" else format_currency(0, curr),
                        f.status,
                        f.assessed_at.strftime("%Y-%m-%d"),
                    ],
                )
                for f in self._fines
            ]
        )
        self.fines_table.apply_theme()

        pays = list_payments()
        self._payments_map = {p.id: p for p in pays}
        self.pays_table.set_rows(
            [
                (
                    p.id,
                    [
                        p.receipt_number,
                        p.student.student_id,
                        p.student.full_name,
                        format_currency(p.amount_paid, curr),
                        p.payment_method,
                        p.reference_no or "—",
                        p.paid_at.strftime("%Y-%m-%d %H:%M"),
                    ],
                )
                for p in pays
            ]
        )
        self.pays_table.apply_theme()

    def _on_fine_select(self, fid: Optional[int]) -> None:
        self.selected_fine_id = fid
        st = "normal" if fid else "disabled"
        self.pay_btn.configure(state=st)
        self.waive_btn.configure(state=st)

    def _on_pay_select(self, pid: Optional[int]) -> None:
        self.selected_payment_id = pid
        self.rcpt_btn.configure(state="normal" if pid else "disabled")

    def _open_pay_dialog(self) -> None:
        if not self.selected_fine_id:
            return
        fine = next((f for f in self._fines if f.id == self.selected_fine_id), None)
        if not fine:
            return
        if fine.status in ("Paid", "Waived"):
            self.toast.show(f"Fine is already {fine.status}.", "info")
            return
        PayFineDialog(self.winfo_toplevel(), user_session=self.user_session, fine=fine, on_saved=self.refresh, toast=self.toast)

    def _waive_selected(self) -> None:
        if not self.selected_fine_id:
            return
        if not ask_confirm(self.winfo_toplevel(), "Waive Fine", "Waive the selected fine balance? (Administrator permission required)", confirm_text="Waive Fine", danger=True):
            return
        try:
            waive_fine(self.user_session, self.selected_fine_id, "Librarian/Admin waiver")
            self.toast.show("Fine waived.", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _open_manual_fine(self) -> None:
        ManualFineDialog(self.winfo_toplevel(), user_session=self.user_session, on_saved=self.refresh, toast=self.toast)

    def _save_payment_receipt(self) -> None:
        if not self.selected_payment_id or self.selected_payment_id not in self._payments_map:
            return
        p = self._payments_map[self.selected_payment_id]
        out = filedialog.asksaveasfilename(defaultextension=".pdf", initialfile=f"Receipt_{p.receipt_number}.pdf", filetypes=[("PDF files", "*.pdf")])
        if not out:
            return
        try:
            path = generate_payment_receipt_pdf(p, out)
            self.toast.show(f"Payment receipt saved: {path.name}", "success")
            try:
                os.startfile(str(path))
            except Exception:
                pass
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _export(self, fmt: str) -> None:
        ext = ".xlsx" if fmt == "excel" else ".pdf"
        out = filedialog.asksaveasfilename(
            defaultextension=ext,
            initialfile=f"LibraryPro_Fines_{date.today().isoformat()}{ext}",
            filetypes=[("Excel", "*.xlsx")] if fmt == "excel" else [("PDF", "*.pdf")],
        )
        if not out:
            return
        try:
            path = export_fines_report(out, self._fines, fmt=fmt)
            self.toast.show(f"Fine report exported to {path.name}.", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")


class PayFineDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, fine, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.fine = fine
        self.on_saved = on_saved
        self.toast = toast

        curr = get_setting("currency_symbol", "₹")
        bal = (fine.amount - fine.paid_amount).quantize(Decimal("0.01"))

        self.title("Record Fine Payment")
        self.geometry("430x360")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Collect Fine Payment", font=theme.font(17, "bold")).pack(anchor="w", padx=22, pady=(16, 4))
        ctk.CTkLabel(
            self,
            text=f"{fine.student.full_name} ({fine.student.student_id})\nRemaining Balance: {curr}{bal:.2f}",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            justify="left",
        ).pack(anchor="w", padx=22, pady=(0, 10))

        self.amt_ent = ctk.CTkEntry(self, height=34, placeholder_text="Amount to pay")
        self.amt_ent.insert(0, f"{bal:.2f}")
        self.amt_ent.pack(fill="x", padx=22, pady=6)

        self.method_var = ctk.StringVar(value="Cash")
        ctk.CTkOptionMenu(self, values=["Cash", "UPI", "Card", "Bank Transfer"], variable=self.method_var, height=34).pack(fill="x", padx=22, pady=6)

        self.ref_ent = ctk.CTkEntry(self, height=34, placeholder_text="Reference / UPI Transaction ID (optional)")
        self.ref_ent.pack(fill="x", padx=22, pady=6)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED, wraplength=380)
        self.err_lbl.pack(anchor="w", padx=22, pady=4)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=14, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Collect Payment", width=140, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        try:
            pay = record_fine_payment(
                self.user_session,
                fine_id=self.fine.id,
                amount_to_pay=self.amt_ent.get(),
                payment_method=self.method_var.get(),
                reference_no=self.ref_ent.get(),
            )
            self.toast.show(f"Payment recorded! Receipt: {pay.receipt_number}", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))


class ManualFineDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.on_saved = on_saved
        self.toast = toast

        self.title("Assess Manual Fine")
        self.geometry("430x340")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Assess Manual / Damage / Lost Book Fine", font=theme.font(16, "bold")).pack(anchor="w", padx=22, pady=(16, 10))
        students = search_students(limit=300)
        self.stu_map = {f"{s.student_id} — {s.full_name}": s.id for s in students}
        vals = list(self.stu_map.keys()) or ["No students"]
        self.stu_var = ctk.StringVar(value=vals[0])
        ctk.CTkOptionMenu(self, values=vals, variable=self.stu_var, height=34).pack(fill="x", padx=22, pady=6)

        self.reason_var = ctk.StringVar(value="Damaged")
        ctk.CTkOptionMenu(self, values=["Damaged", "Lost", "Overdue", "Manual"], variable=self.reason_var, height=34).pack(fill="x", padx=22, pady=6)

        self.amt_ent = ctk.CTkEntry(self, height=34, placeholder_text="Fine Amount (e.g. 250.00)")
        self.amt_ent.pack(fill="x", padx=22, pady=6)
        self.notes_ent = ctk.CTkEntry(self, height=34, placeholder_text="Notes / Book details")
        self.notes_ent.pack(fill="x", padx=22, pady=6)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED)
        self.err_lbl.pack(anchor="w", padx=22, pady=2)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=12, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save Fine", width=120, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        try:
            spk = self.stu_map.get(self.stu_var.get())
            if not spk:
                raise ValueError("Select a student.")
            create_manual_fine(self.user_session, student_pk=spk, reason=self.reason_var.get(), amount=self.amt_ent.get(), notes=self.notes_ent.get())
            self.toast.show("Manual fine recorded.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))
