"""
Book Reservation & Waiting List Management Screen.
"""
from __future__ import annotations

from typing import Dict, Optional

import customtkinter as ctk

from services.book_service import search_books
from services.email_service import enqueue_emails_for_students
from services.reservation_service import cancel_reservation, create_reservation, list_reservations
from ui import theme
from ui.components import Card, PageHeader, SortableTable, ask_confirm
from utils.security import UserSession


class ReservationsView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast, open_add: bool = False):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.selected_res_id: Optional[int] = None
        self._res_map: Dict[int, object] = {}

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = PageHeader(self, "Reservations & Waiting Lists", "Reserve unavailable books, manage waiting queues, and notify students on availability")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkButton(
            hdr.actions_frame,
            text="+ New Reservation",
            height=36,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(13, "bold"),
            command=self._open_new_dialog,
        ).pack(side="left")

        bar = Card(self)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        self.q_ent = ctk.CTkEntry(r, width=260, height=34, placeholder_text="Search code, student, book title...", fg_color=theme.BG_INPUT)
        self.q_ent.pack(side="left", padx=(0, 8))
        self.q_ent.bind("<Return>", lambda _e: self.refresh())

        self.status_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(r, values=["All", "Waiting", "Ready", "Fulfilled", "Cancelled", "Expired"], variable=self.status_var, width=125, height=34, command=lambda _v: self.refresh()).pack(side="left", padx=4)
        ctk.CTkButton(r, text="Filter", width=80, height=34, fg_color=theme.BLUE, text_color="#FFFFFF", command=self.refresh).pack(side="left", padx=6)

        self.cancel_btn = ctk.CTkButton(r, text="Cancel Reservation", width=140, height=34, state="disabled", fg_color=theme.RED_SOFT, text_color=theme.RED, command=self._cancel_selected)
        self.cancel_btn.pack(side="right", padx=4)
        self.notify_btn = ctk.CTkButton(r, text="Queue Notification", width=145, height=34, state="disabled", fg_color=theme.TEAL, text_color="#FFFFFF", command=self._notify_selected)
        self.notify_btn.pack(side="right", padx=4)

        self.table = SortableTable(
            self,
            columns=[
                ("code", "Res Code", 130),
                ("stu", "Student", 160),
                ("course", "Course", 70),
                ("book", "Book Title", 220),
                ("prio", "Queue #", 70),
                ("status", "Status", 85),
                ("res_at", "Reserved At", 125),
                ("exp_at", "Expires At", 125),
            ],
            on_select=self._on_select,
            empty_message="No reservations recorded.",
        )
        self.table.grid(row=2, column=0, sticky="nsew")
        self.refresh()
        if open_add:
            self.after(120, self._open_new_dialog)

    def refresh(self) -> None:
        items = list_reservations(status_filter=self.status_var.get(), query=self.q_ent.get())
        self._res_map = {x.id: x for x in items}
        self.table.set_rows(
            [
                (
                    x.id,
                    [
                        x.reservation_code,
                        f"{x.student.full_name} ({x.student.student_id})",
                        x.student.course.code if x.student.course else "—",
                        x.book_title.title,
                        x.priority_order,
                        x.status,
                        x.reserved_at.strftime("%Y-%m-%d %H:%M"),
                        x.expires_at.strftime("%Y-%m-%d %H:%M") if x.expires_at else "—",
                    ],
                )
                for x in items
            ]
        )
        self.table.apply_theme()

    def _on_select(self, res_id: Optional[int]) -> None:
        self.selected_res_id = res_id
        st = "normal" if res_id else "disabled"
        self.cancel_btn.configure(state=st)
        self.notify_btn.configure(state=st)

    def _cancel_selected(self) -> None:
        if not self.selected_res_id:
            return
        if not ask_confirm(self.winfo_toplevel(), "Cancel Reservation", "Cancel the selected reservation?", confirm_text="Cancel Reservation", danger=True):
            return
        try:
            cancel_reservation(self.user_session, self.selected_res_id)
            self.toast.show("Reservation cancelled.", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _notify_selected(self) -> None:
        if not self.selected_res_id or self.selected_res_id not in self._res_map:
            return
        res = self._res_map[self.selected_res_id]
        queued, skipped = enqueue_emails_for_students(
            self.user_session,
            students=[res.student],
            email_type="Reservation Notification",
            subject="",
            body_template="",
        )
        if queued:
            self.toast.show(f"Reservation email queued for {res.student.full_name} in Email Center.", "success")
        else:
            self.toast.show(skipped[0] if skipped else "Could not queue email.", "warning")

    def _open_new_dialog(self) -> None:
        NewReservationDialog(self.winfo_toplevel(), user_session=self.user_session, on_saved=self.refresh, toast=self.toast)


class NewReservationDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.on_saved = on_saved
        self.toast = toast

        self.title("New Book Reservation")
        self.geometry("480x350")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Reserve a Book", font=theme.font(17, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=22, pady=(16, 10))

        self.stu_ent = ctk.CTkEntry(self, height=34, placeholder_text="Scan Student Barcode or enter Student ID...")
        self.stu_ent.pack(fill="x", padx=22, pady=6)

        titles = search_books(limit=300)
        self.book_map = {f"{b.title[:45]} ({b.author.name if b.author else ''})": b.id for b in titles}
        book_vals = list(self.book_map.keys()) or ["No books available"]
        self.book_var = ctk.StringVar(value=book_vals[0])
        ctk.CTkOptionMenu(self, values=book_vals, variable=self.book_var, height=34).pack(fill="x", padx=22, pady=6)

        self.notes_ent = ctk.CTkEntry(self, height=34, placeholder_text="Optional notes...")
        self.notes_ent.pack(fill="x", padx=22, pady=6)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED, wraplength=430)
        self.err_lbl.pack(anchor="w", padx=22, pady=4)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=14, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Create Reservation", width=150, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self) -> None:
        try:
            bt_id = self.book_map.get(self.book_var.get())
            if not bt_id:
                raise ValueError("No book title selected.")
            res = create_reservation(
                self.user_session,
                student_identifier=self.stu_ent.get(),
                book_title_id=bt_id,
                notes=self.notes_ent.get(),
            )
            self.toast.show(f"Reservation created ({res.status}): {res.reservation_code}", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))
