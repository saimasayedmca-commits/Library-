"""
Dedicated Barcode Scanning, Live Code 128 Preview, and Multi-Label Printing Screen.
Supports USB keyboard-wedge barcode scanners and manual barcode entry.
"""
from __future__ import annotations

import os
from datetime import date
from tkinter import filedialog
from typing import List, Optional, Tuple

import customtkinter as ctk

from services.barcode_service import (
    LABEL_SIZES,
    export_barcode_labels_pdf,
    render_code128_image,
    save_barcode_png,
)
from services.book_service import list_all_copies, lookup_copy_by_barcode
from services.student_service import lookup_student_by_barcode, search_students
from ui import theme
from ui.components import Card, PageHeader, SortableTable
from utils.security import UserSession


class BarcodesView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.print_queue: List[Tuple[str, str, str]] = []  # (barcode, top_lbl, sub_lbl)
        self._preview_ctk_img = None

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Barcode Center & Label Printing", "Scan book or member barcodes, preview Code 128 labels, and print multi-label PDF sheets")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        # Top Scanner Lookup Card
        scan_card = Card(self)
        scan_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        scan_in = ctk.CTkFrame(scan_card, fg_color="transparent")
        scan_in.pack(fill="x", padx=16, pady=12)
        scan_in.grid_columnconfigure(0, weight=1)

        left_s = ctk.CTkFrame(scan_in, fg_color="transparent")
        left_s.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(left_s, text="USB Barcode Scanner / Manual Lookup", font=theme.font(13, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w")
        row_s = ctk.CTkFrame(left_s, fg_color="transparent")
        row_s.pack(fill="x", pady=6)
        self.scan_ent = ctk.CTkEntry(row_s, width=300, height=36, placeholder_text="Scan any book copy or student ID barcode and press Enter...", fg_color=theme.BG_INPUT)
        self.scan_ent.pack(side="left", padx=(0, 8))
        self.scan_ent.bind("<Return>", lambda _e: self._lookup_any())
        ctk.CTkButton(row_s, text="Lookup Barcode", width=130, height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self._lookup_any).pack(side="left", padx=(0, 8))
        ctk.CTkButton(row_s, text="Save PNG", width=95, height=36, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._save_preview_png).pack(side="left")

        self.lookup_result_lbl = ctk.CTkLabel(
            left_s,
            text="Focus the box above and scan with a USB barcode scanner (keyboard-wedge mode).",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            wraplength=560,
            justify="left",
        )
        self.lookup_result_lbl.pack(anchor="w", pady=(2, 0))

        self.preview_lbl = ctk.CTkLabel(scan_in, text="Code 128\nPreview", width=230, height=84, fg_color=theme.BG_SUBTLE, corner_radius=8, text_color=theme.TEXT_MUTED)
        self.preview_lbl.grid(row=0, column=1, padx=(16, 0))

        # Bottom Split: Left = Source Selector | Right = Print Queue & Label Settings
        split = ctk.CTkFrame(self, fg_color="transparent")
        split.grid(row=2, column=0, sticky="nsew")
        split.grid_rowconfigure(0, weight=1)
        split.grid_columnconfigure(0, weight=6)
        split.grid_columnconfigure(1, weight=4)

        src_card = Card(split)
        src_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        src_card.grid_rowconfigure(1, weight=1)
        src_card.grid_columnconfigure(0, weight=1)

        src_top = ctk.CTkFrame(src_card, fg_color="transparent")
        src_top.grid(row=0, column=0, sticky="ew", padx=12, pady=10)
        self.src_mode = ctk.StringVar(value="Book Copies")
        ctk.CTkSegmentedButton(src_top, values=["Book Copies", "Students"], variable=self.src_mode, command=lambda _v: self.refresh()).pack(side="left", padx=(0, 8))
        self.src_search = ctk.CTkEntry(src_top, width=200, height=32, placeholder_text="Filter items...", fg_color=theme.BG_INPUT)
        self.src_search.pack(side="left", padx=4)
        self.src_search.bind("<Return>", lambda _e: self.refresh())
        ctk.CTkButton(src_top, text="Add Selected →", width=115, height=32, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._add_selected_to_queue).pack(side="right", padx=2)
        ctk.CTkButton(src_top, text="Add All", width=75, height=32, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._add_all_to_queue).pack(side="right", padx=4)

        self.src_table = SortableTable(
            src_card,
            columns=[("bc", "Barcode", 130), ("title", "Title / Student Name", 210), ("sub", "Acc No / Course", 135)],
            on_double_click=lambda _p: self._add_selected_to_queue(),
            empty_message="No barcode items found.",
        )
        self.src_table.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        # Right: Print Queue
        q_card = Card(split)
        q_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        q_card.grid_rowconfigure(2, weight=1)
        q_card.grid_columnconfigure(0, weight=1)

        q_hdr = ctk.CTkFrame(q_card, fg_color="transparent")
        q_hdr.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        self.q_title = ctk.CTkLabel(q_hdr, text="Print Queue (0)", font=theme.font(14, "bold"), text_color=theme.TEXT_PRIMARY)
        self.q_title.pack(side="left")
        ctk.CTkButton(q_hdr, text="Clear Queue", width=90, height=28, fg_color=theme.RED_SOFT, text_color=theme.RED, command=self._clear_queue).pack(side="right")

        opts = ctk.CTkFrame(q_card, fg_color=theme.BG_SUBTLE, corner_radius=8)
        opts.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))
        ctk.CTkLabel(opts, text="Label Size:", font=theme.font(11, "bold")).grid(row=0, column=0, padx=10, pady=6, sticky="w")
        self.size_var = ctk.StringVar(value=list(LABEL_SIZES.keys())[1])
        ctk.CTkOptionMenu(opts, values=list(LABEL_SIZES.keys()), variable=self.size_var, width=180, height=30).grid(row=0, column=1, padx=6, pady=6, sticky="ew")
        ctk.CTkLabel(opts, text="Copies Each:", font=theme.font(11, "bold")).grid(row=1, column=0, padx=10, pady=(0, 6), sticky="w")
        self.copies_ent = ctk.CTkEntry(opts, width=80, height=30)
        self.copies_ent.insert(0, "1")
        self.copies_ent.grid(row=1, column=1, padx=6, pady=(0, 6), sticky="w")

        self.q_table = SortableTable(
            q_card,
            columns=[("bc", "Barcode", 120), ("lbl", "Label Text", 160), ("sub", "Sub-Label", 110)],
            empty_message="Add books or students from the left to print labels.",
        )
        self.q_table.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 10))

        ctk.CTkButton(
            q_card,
            text="Generate & Print Barcode Sheet (PDF)",
            height=40,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(13, "bold"),
            command=self._export_labels_pdf,
        ).grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 12))

        self._current_items: List[Tuple[str, str, str]] = []
        self.refresh()
        self.after(120, self.scan_ent.focus_set)

    def refresh(self) -> None:
        q = self.src_search.get().strip()
        items: List[Tuple[str, str, str]] = []
        if self.src_mode.get() == "Book Copies":
            for c in list_all_copies(query=q, limit=300):
                col = c.book_title.course_collection.code if c.book_title.course_collection else "General"
                items.append((c.barcode, c.book_title.title, f"{c.accession_number} | {col}"))
        else:
            for s in search_students(query=q, limit=300):
                course = s.course.code if s.course else "—"
                items.append((s.barcode, s.full_name, f"{s.student_id} | {course}"))

        self._current_items = items
        self.src_table.set_rows([(item, [item[0], item[1], item[2]]) for item in items])
        self.src_table.apply_theme()

    def _show_barcode_preview(self, bc_val: str) -> None:
        pil_img = render_code128_image(bc_val, module_width=0.35, module_height=10.0, write_text=True)
        pil_img.thumbnail((224, 78))
        self._preview_ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=pil_img.size)
        self.preview_lbl.configure(image=self._preview_ctk_img, text="")

    def _lookup_any(self) -> None:
        val = self.scan_ent.get().strip()
        if not val:
            return
        book_res = lookup_copy_by_barcode(val)
        if book_res:
            copy = book_res["copy"]
            bt = book_res["title"]
            active = book_res["active_issue"]
            col = bt.course_collection.code if bt.course_collection else "General"
            txt = f"BOOK COPY: {bt.title} by {bt.author.name if bt.author else '—'} | Acc: {copy.accession_number} | Collection: {col} | Shelf: {copy.shelf_number or '-'} | Status: {copy.status}"
            if active:
                txt += f" | Issued to: {active.student.full_name} ({active.student.student_id}), Due {active.due_date}"
            self.lookup_result_lbl.configure(text=txt, text_color=theme.PRIMARY_TEXT)
            self._show_barcode_preview(copy.barcode)
            return

        stu = lookup_student_by_barcode(val)
        if stu:
            txt = f"STUDENT: {stu.full_name} | ID: {stu.student_id} | Roll: {stu.roll_number} | Course: {stu.course.code if stu.course else '—'} ({stu.semester.name if stu.semester else '—'}) | Status: {stu.membership_status}"
            self.lookup_result_lbl.configure(text=txt, text_color=theme.BLUE)
            self._show_barcode_preview(stu.barcode)
            return

        self.lookup_result_lbl.configure(text=f"Barcode '{val}' is not registered to any book copy or student.", text_color=theme.RED)
        self._show_barcode_preview(val)

    def _save_preview_png(self) -> None:
        val = self.scan_ent.get().strip()
        if not val:
            self.toast.show("Enter or scan a barcode value first.", "warning")
            return
        out = filedialog.asksaveasfilename(defaultextension=".png", initialfile=f"barcode_{val}.png", filetypes=[("PNG image", "*.png")])
        if not out:
            return
        try:
            save_barcode_png(val, out)
            self.toast.show("Barcode PNG saved.", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _add_selected_to_queue(self) -> None:
        item = self.src_table.get_selected_payload()
        if not item:
            return
        if item not in self.print_queue:
            self.print_queue.append(item)
            self._refresh_queue()

    def _add_all_to_queue(self) -> None:
        existing = set(self.print_queue)
        for item in self._current_items:
            if item not in existing:
                self.print_queue.append(item)
        self._refresh_queue()

    def _clear_queue(self) -> None:
        self.print_queue.clear()
        self._refresh_queue()

    def _refresh_queue(self) -> None:
        self.q_title.configure(text=f"Print Queue ({len(self.print_queue)})")
        self.q_table.set_rows([(item, [item[0], item[1], item[2]]) for item in self.print_queue])
        self.q_table.apply_theme()

    def _export_labels_pdf(self) -> None:
        if not self.print_queue:
            self.toast.show("Add at least one barcode to the print queue.", "warning")
            return
        try:
            copies = max(1, int(self.copies_ent.get().strip() or "1"))
        except ValueError:
            self.toast.show("Copies Each must be a valid whole number.", "error")
            return
        out = filedialog.asksaveasfilename(
            title="Save Printable Barcode Labels PDF",
            defaultextension=".pdf",
            initialfile=f"LibraryPro_Barcode_Labels_{date.today().isoformat()}.pdf",
            filetypes=[("PDF files", "*.pdf")],
        )
        if not out:
            return
        try:
            path = export_barcode_labels_pdf(out, self.print_queue, label_size_name=self.size_var.get(), copies_per_item=copies)
            self.toast.show(f"Generated printable barcode sheet: {path.name}", "success")
            try:
                os.startfile(str(path))
            except Exception:
                pass
        except Exception as exc:
            self.toast.show(str(exc), "error")
