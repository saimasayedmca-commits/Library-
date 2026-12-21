"""
Book Catalogue & Physical Copies Management Screen.
Separates Book Titles from Physical Book Copies, supports USB barcode scanning/lookup,
cross-course access policies, multi-copy management, and Excel import/export.
"""
from __future__ import annotations

from datetime import date
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional

import customtkinter as ctk

from services.book_service import (
    add_copies_to_title,
    create_book_title_with_copies,
    delete_book_title,
    export_catalog_to_excel,
    get_book_title_detail,
    import_books_from_excel,
    list_access_policies,
    list_all_copies,
    list_categories,
    lookup_copy_by_barcode,
    search_books,
    update_book_title,
    update_copy_status_or_barcode,
)
from services.course_service import list_courses
from services.inventory_service import list_suppliers
from ui import theme
from ui.components import Card, PageHeader, SortableTable
from utils.security import UserSession


class BooksView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast, open_add: bool = False):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.selected_title_id: Optional[int] = None

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Book Catalogue & Copies", "Manage book titles, physical copies, course collections, access policies, and barcodes")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkButton(hdr.actions_frame, text="Import Excel", height=36, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, hover_color=theme.BG_SUBTLE, command=self._import_excel).pack(side="left", padx=4)
        ctk.CTkButton(hdr.actions_frame, text="Export Excel", height=36, fg_color=theme.BG_SURFACE, border_width=1, border_color=theme.BORDER_STRONG, text_color=theme.TEXT_PRIMARY, hover_color=theme.BG_SUBTLE, command=self._export_excel).pack(side="left", padx=4)
        self.header_delete_btn = ctk.CTkButton(hdr.actions_frame, text="Delete", height=36, width=78, state="disabled", fg_color=theme.RED, hover_color="#B91C1C", text_color="#FFFFFF", command=self._delete_selected)
        self.header_delete_btn.pack(side="left", padx=4)
        ctk.CTkButton(hdr.actions_frame, text="+ Add New Book", height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=lambda: self._open_book_dialog(None)).pack(side="left", padx=(6, 0))

        # Barcode Scanner & Filters Card
        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        # Barcode Lookup Row
        scan_row = ctk.CTkFrame(bar, fg_color=theme.BG_SUBTLE, corner_radius=8)
        scan_row.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(scan_row, text="Scan Book Barcode:", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).pack(side="left", padx=(10, 8), pady=8)
        self.scan_ent = ctk.CTkEntry(scan_row, width=250, height=32, placeholder_text="Scan copy barcode or Accession No...", fg_color=theme.BG_SURFACE)
        self.scan_ent.pack(side="left", padx=(0, 8), pady=8)
        self.scan_ent.bind("<Return>", lambda _e: self._scan_lookup())
        ctk.CTkButton(scan_row, text="Lookup Copy", width=105, height=32, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._scan_lookup).pack(side="left", padx=(0, 8))
        self.scan_res_lbl = ctk.CTkLabel(scan_row, text="Ready for USB barcode scanner input.", font=theme.font(12), text_color=theme.TEXT_SECONDARY)
        self.scan_res_lbl.pack(side="left", padx=6, fill="x", expand=True)
        self.reg_unknown_btn = ctk.CTkButton(scan_row, text="Register Barcode", width=125, height=30, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._register_scanned_barcode)

        # Search & Filter Row
        flt_row = ctk.CTkFrame(bar, fg_color="transparent")
        flt_row.pack(fill="x", padx=12, pady=(4, 10))

        self.search_ent = ctk.CTkEntry(flt_row, width=260, height=34, placeholder_text="Search title, author, ISBN, or barcode...", fg_color=theme.BG_INPUT)
        self.search_ent.pack(side="left", padx=(0, 8))
        self.search_ent.bind("<Return>", lambda _e: self.refresh())

        courses = list_courses()
        self.col_map: Dict[str, Optional[int]] = {"All Collections": None}
        for c in courses:
            self.col_map[f"{c.code} Collection"] = c.id
        self.col_var = ctk.StringVar(value="All Collections")
        ctk.CTkOptionMenu(flt_row, values=list(self.col_map.keys()), variable=self.col_var, width=155, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)

        cats = list_categories()
        self.cat_map: Dict[str, Optional[int]] = {"All Categories": None}
        for c in cats:
            self.cat_map[c.name] = c.id
        self.cat_var = ctk.StringVar(value="All Categories")
        ctk.CTkOptionMenu(flt_row, values=list(self.cat_map.keys()), variable=self.cat_var, width=165, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)

        self.status_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(flt_row, values=["All", "Available", "Issued", "Reserved", "Damaged", "Lost"], variable=self.status_var, width=115, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)

        ctk.CTkButton(flt_row, text="Filter", width=75, height=34, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self.refresh).pack(side="left", padx=6)

        self.copies_btn = ctk.CTkButton(flt_row, text="Manage Copies", width=120, height=34, state="disabled", fg_color=theme.TEAL, text_color="#FFFFFF", command=self._manage_copies)
        self.copies_btn.pack(side="right", padx=4)
        self.edit_btn = ctk.CTkButton(flt_row, text="Edit Title", width=95, height=34, state="disabled", fg_color=theme.BLUE, text_color="#FFFFFF", command=self._edit_selected)
        self.edit_btn.pack(side="right", padx=4)
        self.delete_btn = ctk.CTkButton(flt_row, text="Delete", width=75, height=34, state="disabled", fg_color=theme.RED, text_color="#FFFFFF", command=self._delete_selected)
        self.delete_btn.pack(side="right", padx=4)

        self.table = SortableTable(
            self,
            columns=[
                ("title", "Book Title", 220),
                ("author", "Author", 145),
                ("isbn", "ISBN", 110),
                ("cat", "Category", 125),
                ("col", "Collection", 85),
                ("policy", "Access Policy", 125),
                ("total", "Total", 60),
                ("avail", "Avail", 60),
                ("issued", "Issued", 60),
                ("dmg_lost", "Dmg/Lost", 75),
            ],
            on_select=self._on_select,
            on_double_click=lambda tid: self._open_copies_dialog(tid),
            empty_message="No books in catalogue yet. Click '+ Add New Book' to register titles and physical copies.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")

        self.refresh()
        if open_add:
            self.after(120, lambda: self._open_book_dialog(None))

    def refresh(self) -> None:
        titles = search_books(
            query=self.search_ent.get(),
            course_collection_id=self.col_map.get(self.col_var.get()),
            category_id=self.cat_map.get(self.cat_var.get()),
            status_filter=self.status_var.get(),
        )
        rows = []
        for bt in titles:
            copies = bt.copies or []
            total = len(copies)
            avail = sum(1 for c in copies if c.status == "Available")
            issued = sum(1 for c in copies if c.status == "Issued")
            bad = sum(1 for c in copies if c.status in ("Damaged", "Lost", "Missing", "Disposed"))
            rows.append(
                (
                    bt.id,
                    [
                        bt.title,
                        bt.author.name if bt.author else "—",
                        bt.isbn or "—",
                        bt.category.name if bt.category else "—",
                        bt.course_collection.code if bt.course_collection else "General",
                        bt.access_policy.name if bt.access_policy else bt.access_policy_code,
                        total,
                        avail,
                        issued,
                        bad,
                    ],
                )
            )
        self.table.set_rows(rows)
        self.table.apply_theme()

    def _on_select(self, tid: Optional[int]) -> None:
        self.selected_title_id = tid
        st = "normal" if tid else "disabled"
        self.edit_btn.configure(state=st)
        self.copies_btn.configure(state=st)
        self.delete_btn.configure(state=st)
        self.header_delete_btn.configure(state=st)

    def _scan_lookup(self) -> None:
        val = self.scan_ent.get().strip()
        self.reg_unknown_btn.pack_forget()
        if not val:
            return
        res = lookup_copy_by_barcode(val)
        if not res:
            self.scan_res_lbl.configure(
                text=f"Book barcode not registered: '{val}'.",
                text_color=theme.RED,
            )
            self.reg_unknown_btn.pack(side="right", padx=8)
            return

        copy = res["copy"]
        bt = res["title"]
        active_issue = res["active_issue"]
        col = bt.course_collection.code if bt.course_collection else "General"
        msg = f"{bt.title} | Acc: {copy.accession_number} | Collection: {col} | Shelf: {copy.shelf_number or '-'} | Status: {copy.status}"
        if active_issue:
            msg += f" -> Issued to {active_issue.student.full_name} ({active_issue.student.student_id}), Due {active_issue.due_date}"
        self.scan_res_lbl.configure(text=msg, text_color=theme.PRIMARY_TEXT if copy.status == "Available" else theme.AMBER)

    def _register_scanned_barcode(self) -> None:
        bc = self.scan_ent.get().strip()
        self._open_book_dialog(None, prefill_barcode=bc)

    def _edit_selected(self) -> None:
        if self.selected_title_id:
            self._open_book_dialog(self.selected_title_id)

    def _manage_copies(self) -> None:
        if self.selected_title_id:
            self._open_copies_dialog(self.selected_title_id)

    def _delete_selected(self) -> None:
        if not self.selected_title_id:
            return

        selected = self.table.tree.selection()
        title = self.table.tree.set(selected[0], "title") if selected else "this book"
        if not messagebox.askyesno(
            "Delete Book",
            f"Delete '{title}' and all of its physical copies?\n\nThis cannot be undone.",
            parent=self.winfo_toplevel(),
        ):
            return

        try:
            deleted_title = delete_book_title(self.user_session, self.selected_title_id)
            self.selected_title_id = None
            self._on_select(None)
            self.refresh()
            self.toast.show(f"Deleted '{deleted_title}'.", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _open_book_dialog(self, title_id: Optional[int], prefill_barcode: str = "") -> None:
        BookDialog(
            self.winfo_toplevel(),
            user_session=self.user_session,
            title_id=title_id,
            prefill_barcode=prefill_barcode,
            on_saved=self.refresh,
            toast=self.toast,
        )

    def _open_copies_dialog(self, title_id: int) -> None:
        CopiesDialog(self.winfo_toplevel(), user_session=self.user_session, title_id=title_id, on_saved=self.refresh, toast=self.toast)

    def _import_excel(self) -> None:
        fpath = filedialog.askopenfilename(title="Import Books from Excel", filetypes=[("Excel files", "*.xlsx *.xlsm")])
        if not fpath:
            return
        try:
            count, errs = import_books_from_excel(self.user_session, fpath)
            msg = f"Imported {count} book title(s)."
            if errs:
                msg += f" {len(errs)} skipped: {errs[0]}"
                self.toast.show(msg, "warning")
            else:
                self.toast.show(msg, "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _export_excel(self) -> None:
        out = filedialog.asksaveasfilename(
            title="Export Book Catalogue",
            defaultextension=".xlsx",
            initialfile=f"LibraryPro_Catalog_{date.today().isoformat()}.xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
        )
        if not out:
            return
        try:
            copies = list_all_copies()
            path = export_catalog_to_excel(out, copies)
            self.toast.show(f"Exported {len(copies)} physical copies to {path.name}.", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")


class BookDialog(ctk.CTkToplevel):
    """Add or Edit Book Title (with initial physical copies and course access policy)."""

    def __init__(self, parent, *, user_session: UserSession, title_id: Optional[int], prefill_barcode: str, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.title_id = title_id
        self.on_saved = on_saved
        self.toast = toast

        self.title("Edit Book Title" if title_id else "Add New Book & Copies")
        self.geometry("640x700")
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        bt = get_book_title_detail(title_id) if title_id else None
        cats = list_categories()
        self.cat_map = {c.name: c.id for c in cats}
        courses = list_courses()
        self.col_map: Dict[str, Optional[int]] = {"General (All / Non-Course)": None}
        for c in courses:
            self.col_map[f"{c.code} — {c.name}"] = c.id
        policies = list_access_policies()
        self.pol_map = {p.name: p.code for p in policies}
        suppliers = list_suppliers()
        self.sup_map: Dict[str, Optional[int]] = {"(None)": None}
        for s in suppliers:
            self.sup_map[s.name] = s.id

        ctk.CTkLabel(self, text="Edit Book Metadata" if bt else "Add Book Title & Physical Copies", font=theme.font(18, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=22, pady=(16, 8))

        form = ctk.CTkScrollableFrame(self, fg_color="transparent", height=530)
        form.pack(fill="both", expand=True, padx=18)
        form.grid_columnconfigure(1, weight=1)

        def _ent(r: int, lbl: str, val: str = "", ph: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(form, text=lbl, font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=r, column=0, sticky="w", pady=5, padx=(4, 12))
            e = ctk.CTkEntry(form, height=34, placeholder_text=ph, fg_color=theme.BG_INPUT, border_color=theme.BORDER)
            if val:
                e.insert(0, val)
            e.grid(row=r, column=1, sticky="ew", pady=5, padx=4)
            return e

        self.title_ent = _ent(0, "Book Title *", bt.title if bt else "")
        self.sub_ent = _ent(1, "Subtitle", bt.subtitle or "" if bt else "")
        self.isbn_ent = _ent(2, "ISBN", bt.isbn or "" if bt else "")
        self.author_ent = _ent(3, "Author *", bt.author.name if bt and bt.author else "")
        self.coauthor_ent = _ent(4, "Co-Author", bt.co_author or "" if bt else "")
        self.pub_ent = _ent(5, "Publisher", bt.publisher.name if bt and bt.publisher else "")
        self.edition_ent = _ent(6, "Edition", bt.edition or "" if bt else "")
        self.pubyr_ent = _ent(7, "Publication Year", str(bt.publication_year) if bt and bt.publication_year else "")
        self.subj_ent = _ent(8, "Subject", bt.subject or "" if bt else "")
        self.lang_ent = _ent(9, "Language", bt.language if bt else "English")

        ctk.CTkLabel(form, text="Category *", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=10, column=0, sticky="w", pady=5, padx=(4, 12))
        self.cat_var = ctk.StringVar(value=bt.category.name if bt and bt.category else next(iter(self.cat_map.keys())))
        ctk.CTkOptionMenu(form, values=list(self.cat_map.keys()), variable=self.cat_var, height=34).grid(row=10, column=1, sticky="ew", pady=5, padx=4)

        ctk.CTkLabel(form, text="Course Collection", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=11, column=0, sticky="w", pady=5, padx=(4, 12))
        col_default = "General (All / Non-Course)"
        if bt and bt.course_collection:
            col_default = f"{bt.course_collection.code} — {bt.course_collection.name}"
        self.col_var = ctk.StringVar(value=col_default)
        ctk.CTkOptionMenu(form, values=list(self.col_map.keys()), variable=self.col_var, height=34).grid(row=11, column=1, sticky="ew", pady=5, padx=4)

        ctk.CTkLabel(form, text="Access Policy *", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=12, column=0, sticky="w", pady=5, padx=(4, 12))
        pol_default = bt.access_policy.name if bt and bt.access_policy else "All Courses"
        self.pol_var = ctk.StringVar(value=pol_default)
        ctk.CTkOptionMenu(form, values=list(self.pol_map.keys()), variable=self.pol_var, height=34, command=self._on_policy_change).grid(row=12, column=1, sticky="ew", pady=5, padx=4)

        # Allowed courses checklist (shown when policy == Selected Courses)
        self.sel_courses_frame = ctk.CTkFrame(form, fg_color=theme.BG_SUBTLE, corner_radius=8)
        self.allowed_vars: Dict[int, ctk.BooleanVar] = {}
        existing_allowed = {c.id for c in bt.allowed_courses} if bt else set()
        ctk.CTkLabel(self.sel_courses_frame, text="Allowed Courses (for Selected Courses policy):", font=theme.font(11, "bold"), text_color=theme.TEXT_SECONDARY).pack(anchor="w", padx=10, pady=(6, 4))
        cb_row = ctk.CTkFrame(self.sel_courses_frame, fg_color="transparent")
        cb_row.pack(fill="x", padx=10, pady=(0, 8))
        for c in courses:
            v = ctk.BooleanVar(value=c.id in existing_allowed)
            self.allowed_vars[c.id] = v
            ctk.CTkCheckBox(cb_row, text=c.code, variable=v, width=78, font=theme.font(11)).pack(side="left", padx=4)
        self._on_policy_change(self.pol_var.get())

        if not bt:
            ctk.CTkLabel(form, text="Initial Physical Copies", font=theme.font(14, "bold"), text_color=theme.PRIMARY_TEXT).grid(row=14, column=0, columnspan=2, sticky="w", pady=(14, 4), padx=4)
            self.copies_ent = _ent(15, "Number of Copies *", "1")
            self.bc_ent = _ent(16, "Existing Barcode (if 1 copy)", prefill_barcode, "Leave blank to auto-generate")
            self.acc_ent = _ent(17, "Accession No (if 1 copy)", "", "Leave blank to auto-generate")
            self.shelf_ent = _ent(18, "Shelf Number", "", "e.g., S-04")
            self.rack_ent = _ent(19, "Rack Number", "", "e.g., R-12")
            self.price_ent = _ent(20, "Book Price", "0.00")
            self.pdate_ent = _ent(21, "Purchase Date (YYYY-MM-DD)", date.today().isoformat())

            ctk.CTkLabel(form, text="Supplier", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=22, column=0, sticky="w", pady=5, padx=(4, 12))
            self.sup_var = ctk.StringVar(value="(None)")
            ctk.CTkOptionMenu(form, values=list(self.sup_map.keys()), variable=self.sup_var, height=34).grid(row=22, column=1, sticky="ew", pady=5, padx=4)

            ctk.CTkLabel(form, text="Book Condition", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(row=23, column=0, sticky="w", pady=5, padx=(4, 12))
            self.cond_var = ctk.StringVar(value="Good")
            ctk.CTkOptionMenu(form, values=["New", "Good", "Fair"], variable=self.cond_var, height=34).grid(row=23, column=1, sticky="ew", pady=5, padx=4)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED, wraplength=580)
        self.err_lbl.pack(anchor="w", padx=22, pady=(4, 0))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=12)
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save Book", width=130, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=self._save).pack(side="right")

    def _on_policy_change(self, val: str) -> None:
        if self.pol_map.get(val) == "SELECTED_COURSES":
            self.sel_courses_frame.grid(row=13, column=0, columnspan=2, sticky="ew", padx=4, pady=6)
        else:
            self.sel_courses_frame.grid_forget()

    def _save(self) -> None:
        self.err_lbl.configure(text="")
        try:
            pol_code = self.pol_map[self.pol_var.get()]
            allowed_ids = [cid for cid, var in self.allowed_vars.items() if var.get()] if pol_code == "SELECTED_COURSES" else []
            if pol_code == "SELECTED_COURSES" and not allowed_ids:
                raise ValueError("Select at least one allowed course for the 'Selected Courses' access policy.")

            if self.title_id:
                update_book_title(
                    self.user_session,
                    self.title_id,
                    title=self.title_ent.get(),
                    subtitle=self.sub_ent.get(),
                    isbn=self.isbn_ent.get(),
                    author_name=self.author_ent.get(),
                    co_author=self.coauthor_ent.get(),
                    publisher_name=self.pub_ent.get(),
                    edition=self.edition_ent.get(),
                    publication_year=self.pubyr_ent.get(),
                    subject=self.subj_ent.get(),
                    language=self.lang_ent.get(),
                    category_id=self.cat_map[self.cat_var.get()],
                    course_collection_id=self.col_map[self.col_var.get()],
                    access_policy_code=pol_code,
                    allowed_course_ids=allowed_ids,
                )
                self.toast.show("Book title updated.", "success")
            else:
                create_book_title_with_copies(
                    self.user_session,
                    title=self.title_ent.get(),
                    subtitle=self.sub_ent.get(),
                    isbn=self.isbn_ent.get(),
                    author_name=self.author_ent.get(),
                    co_author=self.coauthor_ent.get(),
                    publisher_name=self.pub_ent.get(),
                    edition=self.edition_ent.get(),
                    publication_year=self.pubyr_ent.get(),
                    subject=self.subj_ent.get(),
                    language=self.lang_ent.get(),
                    category_id=self.cat_map[self.cat_var.get()],
                    course_collection_id=self.col_map[self.col_var.get()],
                    access_policy_code=pol_code,
                    allowed_course_ids=allowed_ids,
                    num_copies=self.copies_ent.get(),
                    explicit_barcode=self.bc_ent.get(),
                    explicit_accession_number=self.acc_ent.get(),
                    shelf_number=self.shelf_ent.get(),
                    rack_number=self.rack_ent.get(),
                    price=self.price_ent.get(),
                    purchase_date=self.pdate_ent.get(),
                    supplier_id=self.sup_map.get(self.sup_var.get()),
                    book_condition=self.cond_var.get(),
                )
                self.toast.show("Book and physical copies added.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))


class CopiesDialog(ctk.CTkToplevel):
    """View, add, and update physical copies (barcodes, shelf, Damaged/Lost status) for a Book Title."""

    def __init__(self, parent, *, user_session: UserSession, title_id: int, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.title_id = title_id
        self.on_saved = on_saved
        self.toast = toast
        self.selected_copy_id: Optional[int] = None

        bt = get_book_title_detail(title_id)
        self.title(f"Physical Copies — {bt.title if bt else ''}")
        self.geometry("760x560")
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text=f"{bt.title} ({bt.author.name if bt.author else ''})", font=theme.font(17, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=20, pady=(16, 4))
        ctk.CTkLabel(self, text="Every physical copy has a unique Accession Number and Barcode.", font=theme.font(12), text_color=theme.TEXT_SECONDARY).pack(anchor="w", padx=20, pady=(0, 10))

        self.table = SortableTable(
            self,
            columns=[
                ("acc", "Accession No", 125),
                ("bc", "Barcode", 140),
                ("shelf", "Shelf", 75),
                ("rack", "Rack", 75),
                ("cond", "Condition", 90),
                ("status", "Status", 95),
                ("price", "Price", 75),
            ],
            on_select=self._on_copy_select,
            height=9,
        )
        self.table.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        # Add more copies bar
        add_bar = Card(self)
        add_bar.pack(fill="x", padx=20, pady=(0, 10))
        ar = ctk.CTkFrame(add_bar, fg_color="transparent")
        ar.pack(fill="x", padx=12, pady=8)
        ctk.CTkLabel(ar, text="Add Copies:", font=theme.font(12, "bold")).pack(side="left", padx=(0, 6))
        self.add_cnt = ctk.CTkEntry(ar, width=55, height=30, placeholder_text="Qty")
        self.add_cnt.insert(0, "1")
        self.add_cnt.pack(side="left", padx=4)
        self.add_bc = ctk.CTkEntry(ar, width=155, height=30, placeholder_text="Existing barcode (if 1)")
        self.add_bc.pack(side="left", padx=4)
        self.add_shelf = ctk.CTkEntry(ar, width=80, height=30, placeholder_text="Shelf")
        self.add_shelf.pack(side="left", padx=4)
        self.add_price = ctk.CTkEntry(ar, width=75, height=30, placeholder_text="Price")
        self.add_price.insert(0, "0.00")
        self.add_price.pack(side="left", padx=4)
        ctk.CTkButton(ar, text="+ Add Copies", width=110, height=30, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._add_copies).pack(side="right")

        # Update selected copy bar
        upd_bar = Card(self)
        upd_bar.pack(fill="x", padx=20, pady=(0, 16))
        ur = ctk.CTkFrame(upd_bar, fg_color="transparent")
        ur.pack(fill="x", padx=12, pady=8)
        ctk.CTkLabel(ur, text="Selected Copy:", font=theme.font(12, "bold")).pack(side="left", padx=(0, 8))
        self.upd_bc = ctk.CTkEntry(ur, width=150, height=30, placeholder_text="Barcode")
        self.upd_bc.pack(side="left", padx=4)
        self.upd_cond = ctk.StringVar(value="Good")
        ctk.CTkOptionMenu(ur, values=["New", "Good", "Fair", "Damaged", "Lost", "Disposed"], variable=self.upd_cond, width=110, height=30).pack(side="left", padx=4)
        self.upd_status = ctk.StringVar(value="Available")
        ctk.CTkOptionMenu(ur, values=["Available", "Damaged", "Lost", "Missing", "Disposed"], variable=self.upd_status, width=110, height=30).pack(side="left", padx=4)
        self.upd_btn = ctk.CTkButton(ur, text="Update Copy", width=110, height=30, state="disabled", fg_color=theme.BLUE, text_color="#FFFFFF", command=self._update_copy)
        self.upd_btn.pack(side="right")

        self._reload()

    def _reload(self) -> None:
        bt = get_book_title_detail(self.title_id)
        copies = bt.copies if bt else []
        self._copies_map = {c.id: c for c in copies}
        self.table.set_rows(
            [
                (
                    c.id,
                    [
                        c.accession_number,
                        c.barcode,
                        c.shelf_number or "—",
                        c.rack_number or "—",
                        c.book_condition,
                        c.status,
                        f"{c.price:.2f}",
                    ],
                )
                for c in copies
            ]
        )

    def _on_copy_select(self, copy_id: Optional[int]) -> None:
        self.selected_copy_id = copy_id
        if not copy_id or copy_id not in self._copies_map:
            self.upd_btn.configure(state="disabled")
            return
        c = self._copies_map[copy_id]
        self.upd_btn.configure(state="normal")
        self.upd_bc.delete(0, "end")
        self.upd_bc.insert(0, c.barcode)
        self.upd_cond.set(c.book_condition)
        if c.status in ("Available", "Damaged", "Lost", "Missing", "Disposed"):
            self.upd_status.set(c.status)

    def _add_copies(self) -> None:
        try:
            add_copies_to_title(
                self.user_session,
                self.title_id,
                count=self.add_cnt.get(),
                explicit_barcode=self.add_bc.get(),
                shelf_number=self.add_shelf.get(),
                price=self.add_price.get(),
            )
            self.add_bc.delete(0, "end")
            self.toast.show("Copy/copies added.", "success")
            self._reload()
            self.on_saved()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _update_copy(self) -> None:
        if not self.selected_copy_id:
            return
        try:
            update_copy_status_or_barcode(
                self.user_session,
                self.selected_copy_id,
                barcode_value=self.upd_bc.get(),
                book_condition=self.upd_cond.get(),
                status=self.upd_status.get(),
            )
            self.toast.show("Copy updated.", "success")
            self._reload()
            self.on_saved()
        except Exception as exc:
            self.toast.show(str(exc), "error")
