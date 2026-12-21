"""
Acquisitions, Suppliers, Stock Verification, and Damaged/Lost/Disposal Inventory Screen.
"""
from __future__ import annotations

from datetime import date
from typing import Dict, Optional

import customtkinter as ctk

from services.book_service import list_all_copies, search_books, update_copy_status_or_barcode
from services.inventory_service import (
    create_supplier,
    get_acquisition_summary,
    list_inventory_records,
    list_purchases,
    list_suppliers,
    record_purchase_with_copies,
    record_stock_verification,
)
from services.settings_service import get_setting
from ui import theme
from ui.components import Card, PageHeader, SortableTable, StatCard
from utils.helpers import format_currency
from utils.security import UserSession


class InventoryView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Acquisitions & Inventory", "Manage suppliers, book purchase invoices, stock verification audits, and damaged/lost copies")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkButton(hdr.actions_frame, text="+ Add Supplier", height=36, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, command=self._open_add_supplier).pack(side="left", padx=4)
        ctk.CTkButton(hdr.actions_frame, text="+ Record Purchase Invoice", height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=self._open_add_purchase).pack(side="left", padx=4)

        kpi = ctk.CTkFrame(self, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for i in range(4):
            kpi.grid_columnconfigure(i, weight=1, uniform="ikpi")
        self.k_exp = StatCard(kpi, title="Total Expenditure", value="0.00", subtext="Recorded purchases", icon_text="💰", accent_bg=theme.PRIMARY_SOFT, accent_fg=theme.PRIMARY_TEXT)
        self.k_exp.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.k_inv = StatCard(kpi, title="Purchase Invoices", value="0", subtext="Acquisitions", icon_text="🧾", accent_bg=theme.BLUE_SOFT, accent_fg=theme.BLUE)
        self.k_inv.grid(row=0, column=1, sticky="nsew", padx=6)
        self.k_dmg = StatCard(kpi, title="Damaged / Disposed", value="0", subtext="Physical copies", icon_text="🔧", accent_bg=theme.AMBER_SOFT, accent_fg=theme.AMBER)
        self.k_dmg.grid(row=0, column=2, sticky="nsew", padx=6)
        self.k_lost = StatCard(kpi, title="Lost / Missing", value="0", subtext="Requires review", icon_text="🔍", accent_bg=theme.RED_SOFT, accent_fg=theme.RED)
        self.k_lost.grid(row=0, column=3, sticky="nsew", padx=(6, 0))

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=theme.BG_SURFACE,
            segmented_button_fg_color=theme.BG_SUBTLE,
            segmented_button_selected_color=theme.PRIMARY,
        )
        self.tabs.grid(row=2, column=0, sticky="nsew")
        t_pur = self.tabs.add("Purchase Invoices")
        t_sup = self.tabs.add("Suppliers")
        t_ver = self.tabs.add("Stock Verification")
        t_bad = self.tabs.add("Damaged / Lost / Disposal")

        # Tab 1: Purchases
        t_pur.grid_rowconfigure(0, weight=1)
        t_pur.grid_columnconfigure(0, weight=1)
        self.pur_table = SortableTable(
            t_pur,
            columns=[("inv", "Invoice No", 130), ("sup", "Supplier", 200), ("date", "Purchase Date", 110), ("amt", "Total Amount", 120), ("notes", "Notes", 280)],
            empty_message="No purchase invoices recorded yet.",
        )
        self.pur_table.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        # Tab 2: Suppliers
        t_sup.grid_rowconfigure(0, weight=1)
        t_sup.grid_columnconfigure(0, weight=1)
        self.sup_table = SortableTable(
            t_sup,
            columns=[("name", "Supplier Name", 200), ("contact", "Contact Person", 150), ("phone", "Phone", 120), ("email", "Email", 180), ("tax", "Tax/GST ID", 120)],
            empty_message="No suppliers added yet.",
        )
        self.sup_table.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        # Tab 3: Stock Verification
        t_ver.grid_rowconfigure(1, weight=1)
        t_ver.grid_columnconfigure(0, weight=1)
        vbar = Card(t_ver)
        vbar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        vr = ctk.CTkFrame(vbar, fg_color="transparent")
        vr.pack(fill="x", padx=12, pady=10)
        self.audit_name_ent = ctk.CTkEntry(vr, width=180, height=32)
        self.audit_name_ent.insert(0, f"Audit-{date.today().strftime('%Y-%m')}")
        self.audit_name_ent.pack(side="left", padx=(0, 8))
        self.ver_bc_ent = ctk.CTkEntry(vr, width=220, height=32, placeholder_text="Scan copy barcode / Acc No...")
        self.ver_bc_ent.pack(side="left", padx=(0, 8))
        self.ver_bc_ent.bind("<Return>", lambda _e: self._verify_copy())
        self.ver_obs_var = ctk.StringVar(value="Present")
        ctk.CTkOptionMenu(vr, values=["Present", "Missing", "Damaged", "Disposed"], variable=self.ver_obs_var, width=115, height=32).pack(side="left", padx=(0, 8))
        ctk.CTkButton(vr, text="Verify Copy", width=110, height=32, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._verify_copy).pack(side="left")

        self.ver_table = SortableTable(
            t_ver,
            columns=[("audit", "Audit Name", 130), ("bc", "Barcode", 120), ("title", "Book Title", 220), ("exp", "Expected", 95), ("obs", "Observed", 95), ("date", "Verified At", 130)],
            empty_message="No stock verification scans yet.",
        )
        self.ver_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        # Tab 4: Damaged / Lost / Disposed
        t_bad.grid_rowconfigure(1, weight=1)
        t_bad.grid_columnconfigure(0, weight=1)
        b_bar = ctk.CTkFrame(t_bad, fg_color="transparent")
        b_bar.grid(row=0, column=0, sticky="ew", padx=8, pady=6)
        self.bad_status_var = ctk.StringVar(value="Damaged")
        ctk.CTkOptionMenu(b_bar, values=["Damaged", "Lost", "Missing", "Disposed"], variable=self.bad_status_var, width=130, height=32, command=lambda _v: self.refresh()).pack(side="left")
        ctk.CTkButton(b_bar, text="Mark Selected Disposed", width=165, height=32, fg_color=theme.RED_SOFT, text_color=theme.RED, command=lambda: self._update_bad_copy("Disposed")).pack(side="right", padx=4)
        ctk.CTkButton(b_bar, text="Restore Available", width=135, height=32, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=lambda: self._update_bad_copy("Available")).pack(side="right", padx=4)

        self.bad_table = SortableTable(
            t_bad,
            columns=[("acc", "Accession No", 120), ("bc", "Barcode", 130), ("title", "Book Title", 240), ("cond", "Condition", 95), ("status", "Status", 95), ("price", "Price", 90)],
            empty_message="No copies in this status.",
        )
        self.bad_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        self.refresh()

    def refresh(self) -> None:
        curr = get_setting("currency_symbol", "₹")
        sm = get_acquisition_summary()
        self.k_exp.update_values(format_currency(sm["total_expenditure"], curr))
        self.k_inv.update_values(str(sm["total_invoices"]))
        self.k_dmg.update_values(str(sm["damaged"] + sm["disposed"]))
        self.k_lost.update_values(str(sm["lost"] + sm["missing"]))

        self.pur_table.set_rows(
            [(p.id, [p.invoice_number, p.supplier.name if p.supplier else "—", p.purchase_date.isoformat(), format_currency(p.total_amount, curr), p.notes or "—"]) for p in list_purchases()]
        )
        self.sup_table.set_rows(
            [(s.id, [s.name, s.contact_person or "—", s.phone or "—", s.email or "—", s.tax_id or "—"]) for s in list_suppliers()]
        )
        self.ver_table.set_rows(
            [(v.id, [v.audit_name, v.book_copy.barcode, v.book_copy.book_title.title, v.expected_status, v.observed_status, v.verified_at.strftime("%Y-%m-%d %H:%M")]) for v in list_inventory_records()]
        )
        self.bad_table.set_rows(
            [(c.id, [c.accession_number, c.barcode, c.book_title.title, c.book_condition, c.status, format_currency(c.price, curr)]) for c in list_all_copies(status_filter=self.bad_status_var.get())]
        )
        for t in (self.pur_table, self.sup_table, self.ver_table, self.bad_table):
            t.apply_theme()

    def _verify_copy(self) -> None:
        try:
            rec = record_stock_verification(
                self.user_session,
                audit_name=self.audit_name_ent.get(),
                copy_barcode=self.ver_bc_ent.get(),
                observed_status=self.ver_obs_var.get(),
            )
            self.toast.show(f"Verified copy {rec.book_copy.barcode}: {rec.observed_status}", "success")
            self.ver_bc_ent.delete(0, "end")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _update_bad_copy(self, new_status: str) -> None:
        cid = self.bad_table.get_selected_payload()
        if not cid:
            self.toast.show("Select a copy row first.", "warning")
            return
        try:
            cond = "Good" if new_status == "Available" else new_status
            update_copy_status_or_barcode(self.user_session, cid, status=new_status, book_condition=cond)
            self.toast.show(f"Copy marked {new_status}.", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _open_add_supplier(self) -> None:
        SupplierDialog(self.winfo_toplevel(), user_session=self.user_session, on_saved=self.refresh, toast=self.toast)

    def _open_add_purchase(self) -> None:
        PurchaseDialog(self.winfo_toplevel(), user_session=self.user_session, on_saved=self.refresh, toast=self.toast)


class SupplierDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.on_saved = on_saved
        self.toast = toast
        self.title("Add Supplier")
        self.geometry("420x380")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Register Book Supplier / Vendor", font=theme.font(16, "bold")).pack(anchor="w", padx=22, pady=(16, 10))
        self.name_ent = ctk.CTkEntry(self, height=34, placeholder_text="Supplier Name *")
        self.name_ent.pack(fill="x", padx=22, pady=5)
        self.con_ent = ctk.CTkEntry(self, height=34, placeholder_text="Contact Person")
        self.con_ent.pack(fill="x", padx=22, pady=5)
        self.phone_ent = ctk.CTkEntry(self, height=34, placeholder_text="Phone")
        self.phone_ent.pack(fill="x", padx=22, pady=5)
        self.email_ent = ctk.CTkEntry(self, height=34, placeholder_text="Email")
        self.email_ent.pack(fill="x", padx=22, pady=5)
        self.tax_ent = ctk.CTkEntry(self, height=34, placeholder_text="GST / Tax ID")
        self.tax_ent.pack(fill="x", padx=22, pady=5)
        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED)
        self.err_lbl.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=12, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save Supplier", width=130, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        try:
            create_supplier(self.user_session, name=self.name_ent.get(), contact_person=self.con_ent.get(), phone=self.phone_ent.get(), email=self.email_ent.get(), tax_id=self.tax_ent.get())
            self.toast.show("Supplier added.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))


class PurchaseDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.on_saved = on_saved
        self.toast = toast
        self.title("Record Purchase Invoice")
        self.geometry("480x450")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Record Book Purchase & Add Copies", font=theme.font(16, "bold")).pack(anchor="w", padx=22, pady=(16, 10))
        self.inv_ent = ctk.CTkEntry(self, height=34, placeholder_text="Invoice Number * (e.g. INV-2026-001)")
        self.inv_ent.pack(fill="x", padx=22, pady=5)

        sups = list_suppliers()
        self.sup_map = {s.name: s.id for s in sups}
        svals = list(self.sup_map.keys()) or ["Add a supplier first"]
        self.sup_var = ctk.StringVar(value=svals[0])
        ctk.CTkOptionMenu(self, values=svals, variable=self.sup_var, height=34).pack(fill="x", padx=22, pady=5)

        books = search_books(limit=300)
        self.book_map = {f"{b.title[:44]}": b.id for b in books}
        bvals = list(self.book_map.keys()) or ["Add a book title first"]
        self.book_var = ctk.StringVar(value=bvals[0])
        ctk.CTkOptionMenu(self, values=bvals, variable=self.book_var, height=34).pack(fill="x", padx=22, pady=5)

        self.date_ent = ctk.CTkEntry(self, height=34)
        self.date_ent.insert(0, date.today().isoformat())
        self.date_ent.pack(fill="x", padx=22, pady=5)
        self.qty_ent = ctk.CTkEntry(self, height=34, placeholder_text="Quantity *")
        self.qty_ent.insert(0, "1")
        self.qty_ent.pack(fill="x", padx=22, pady=5)
        self.price_ent = ctk.CTkEntry(self, height=34, placeholder_text="Unit Price *")
        self.price_ent.insert(0, "450.00")
        self.price_ent.pack(fill="x", padx=22, pady=5)
        self.notes_ent = ctk.CTkEntry(self, height=34, placeholder_text="Notes (optional)")
        self.notes_ent.pack(fill="x", padx=22, pady=5)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED)
        self.err_lbl.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=12, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save Purchase", width=130, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        try:
            sid = self.sup_map.get(self.sup_var.get())
            bid = self.book_map.get(self.book_var.get())
            if not sid:
                raise ValueError("Create a supplier first.")
            if not bid:
                raise ValueError("Create a book title in Catalogue first.")
            record_purchase_with_copies(
                self.user_session,
                invoice_number=self.inv_ent.get(),
                supplier_id=sid,
                purchase_date_val=self.date_ent.get(),
                book_title_id=bid,
                quantity=self.qty_ent.get(),
                unit_price=self.price_ent.get(),
                notes=self.notes_ent.get(),
            )
            self.toast.show("Purchase invoice & new copies saved.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))
