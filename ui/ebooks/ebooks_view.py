"""
Optional Local E-Book Catalogue Screen (local files only, no student portal).
"""
from __future__ import annotations

import os
from tkinter import filedialog
from typing import Dict, Optional

import customtkinter as ctk

from services.book_service import list_categories
from services.course_service import list_courses
from services.ebook_service import add_ebook, list_ebooks, record_ebook_access
from ui import theme
from ui.components import Card, PageHeader, SortableTable
from utils.security import UserSession


class EBooksView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.selected_id: Optional[int] = None

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Local E-Book Catalogue", "Manage locally stored PDF/EPUB academic resources by course and category")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkButton(hdr.actions_frame, text="+ Add Local E-Book", height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=self._open_add).pack(side="left")

        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        self.q_ent = ctk.CTkEntry(r, width=250, height=34, placeholder_text="Search title, author, ISBN...")
        self.q_ent.pack(side="left", padx=(0, 8))
        self.q_ent.bind("<Return>", lambda _e: self.refresh())

        self.c_map: Dict[str, Optional[int]] = {"All Collections": None}
        for c in list_courses():
            self.c_map[c.code] = c.id
        self.c_var = ctk.StringVar(value="All Collections")
        ctk.CTkOptionMenu(r, values=list(self.c_map.keys()), variable=self.c_var, width=140, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)

        self.open_btn = ctk.CTkButton(r, text="Open Selected E-Book", width=165, height=34, state="disabled", fg_color=theme.BLUE, text_color="#FFFFFF", command=self._open_selected)
        self.open_btn.pack(side="right")

        self.table = SortableTable(
            self,
            columns=[("title", "E-Book Title", 240), ("author", "Author", 160), ("col", "Course Collection", 110), ("cat", "Category", 130), ("fmt", "Format", 75), ("size", "Size (KB)", 85), ("hits", "Accesses", 80)],
            on_select=lambda eid: (setattr(self, "selected_id", eid), self.open_btn.configure(state="normal" if eid else "disabled")),
            on_double_click=lambda _eid: self._open_selected(),
            empty_message="No local e-books added yet.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")
        self.refresh()

    def refresh(self) -> None:
        items = list_ebooks(query=self.q_ent.get(), course_id=self.c_map.get(self.c_var.get()))
        self.table.set_rows(
            [
                (
                    e.id,
                    [
                        e.title,
                        e.author,
                        e.course_collection.code if e.course_collection else "General",
                        e.category.name if e.category else "—",
                        e.file_format,
                        round(e.file_size_bytes / 1024, 1),
                        e.access_count,
                    ],
                )
                for e in items
            ]
        )
        self.table.apply_theme()

    def _open_selected(self) -> None:
        if not self.selected_id:
            return
        try:
            fpath = record_ebook_access(self.user_session, self.selected_id)
            self.refresh()
            try:
                os.startfile(fpath)
            except Exception:
                self.toast.show(f"E-Book path: {fpath}", "info")
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _open_add(self) -> None:
        AddEBookDialog(self.winfo_toplevel(), user_session=self.user_session, on_saved=self.refresh, toast=self.toast)


class AddEBookDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.on_saved = on_saved
        self.toast = toast
        self.file_path = ""
        self.title("Add Local E-Book")
        self.geometry("460x390")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Add Local E-Book to Catalogue", font=theme.font(16, "bold")).pack(anchor="w", padx=22, pady=(16, 10))
        self.title_ent = ctk.CTkEntry(self, height=34, placeholder_text="E-Book Title *")
        self.title_ent.pack(fill="x", padx=22, pady=5)
        self.auth_ent = ctk.CTkEntry(self, height=34, placeholder_text="Author *")
        self.auth_ent.pack(fill="x", padx=22, pady=5)

        self.cat_map = {c.name: c.id for c in list_categories()}
        self.cat_var = ctk.StringVar(value=next(iter(self.cat_map.keys())))
        ctk.CTkOptionMenu(self, values=list(self.cat_map.keys()), variable=self.cat_var, height=34).pack(fill="x", padx=22, pady=5)

        self.col_map: Dict[str, Optional[int]] = {"General": None}
        for c in list_courses():
            self.col_map[c.code] = c.id
        self.col_var = ctk.StringVar(value="General")
        ctk.CTkOptionMenu(self, values=list(self.col_map.keys()), variable=self.col_var, height=34).pack(fill="x", padx=22, pady=5)

        frow = ctk.CTkFrame(self, fg_color="transparent")
        frow.pack(fill="x", padx=22, pady=6)
        self.file_lbl = ctk.CTkLabel(frow, text="No file selected", font=theme.font(11), text_color=theme.TEXT_SECONDARY)
        self.file_lbl.pack(side="left")
        ctk.CTkButton(frow, text="Choose PDF/EPUB", width=130, height=30, command=self._choose).pack(side="right")

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED)
        self.err_lbl.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=12, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save E-Book", width=120, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _choose(self):
        f = filedialog.askopenfilename(filetypes=[("E-Books", "*.pdf *.epub *.djvu"), ("All files", "*.*")])
        if f:
            self.file_path = f
            self.file_lbl.configure(text=os.path.basename(f))

    def _save(self):
        try:
            add_ebook(
                self.user_session,
                title=self.title_ent.get(),
                author=self.auth_ent.get(),
                source_file_path=self.file_path,
                category_id=self.cat_map.get(self.cat_var.get()),
                course_collection_id=self.col_map.get(self.col_var.get()),
            )
            self.toast.show("Local e-book added.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))
