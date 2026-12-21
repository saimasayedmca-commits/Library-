"""
Dedicated Email Center & Notification Settings Screen.
Supports individual, course-wise, selected, and broadcast emails; live preview;
queue/history with accurate Sent_Accepted vs Delivered vs Bounced/Failed tracking;
retry handling; and DPAPI-protected SMTP configuration.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import customtkinter as ctk

from config import SMTPConfig, load_smtp_config, save_smtp_config
from services.course_service import list_courses
from services.email_service import (
    EMAIL_TYPES,
    enqueue_emails_for_students,
    list_email_history,
    list_email_queue,
    process_email_queue,
    render_email_preview,
    retry_failed_emails,
    test_smtp_connection,
)
from services.student_service import search_students
from ui import theme
from ui.components import Card, PageHeader, SortableTable
from utils.security import UserSession


class EmailCenterView(ctk.CTkFrame):
    def __init__(self, master, *, user_session: UserSession, toast):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        PageHeader(
            self,
            "Email Center & Alerts",
            "Send library notifications, track delivery/bounce queue status, and configure local SMTP credentials",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 12))

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=theme.BG_SURFACE,
            segmented_button_fg_color=theme.BG_SUBTLE,
            segmented_button_selected_color=theme.PRIMARY,
        )
        self.tabs.grid(row=1, column=0, sticky="nsew")

        t_compose = self.tabs.add("Compose & Send")
        t_queue = self.tabs.add("Queue & Sending History")
        t_smtp = self.tabs.add("SMTP & SMS Configuration")

        self._build_compose_tab(t_compose)
        self._build_queue_tab(t_queue)
        self._build_smtp_tab(t_smtp)
        self.refresh()

    def _build_compose_tab(self, parent) -> None:
        parent.grid_rowconfigure(0, weight=1)
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_columnconfigure(1, weight=1)

        left = Card(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(8, 4), pady=8)
        left.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(left, text="1. Recipients & Template", font=theme.font(15, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 8))

        ctk.CTkLabel(left, text="Target Audience:", font=theme.font(12, "bold")).grid(row=1, column=0, sticky="w", padx=14, pady=6)
        self.target_mode = ctk.StringVar(value="Individual Student")
        ctk.CTkOptionMenu(
            left,
            values=["Individual Student", "Entire Course", "Selected Students (Search)", "All Active Students"],
            variable=self.target_mode,
            height=34,
            command=self._on_target_change,
        ).grid(row=1, column=1, sticky="ew", padx=14, pady=6)

        courses = list_courses(active_only=True)
        self.course_map = {f"{c.code} — {c.name}": c.id for c in courses}
        self.course_var = ctk.StringVar(value=next(iter(self.course_map.keys()), ""))
        self.course_menu = ctk.CTkOptionMenu(left, values=list(self.course_map.keys()) or ["No courses"], variable=self.course_var, height=34)

        students = search_students(status="Active", limit=300)
        self.stu_map = {f"{s.student_id} — {s.full_name} ({s.email or 'no email'})": s for s in students}
        self.stu_var = ctk.StringVar(value=next(iter(self.stu_map.keys()), "No students"))
        self.stu_menu = ctk.CTkOptionMenu(left, values=list(self.stu_map.keys()) or ["No students"], variable=self.stu_var, height=34)
        self.stu_menu.grid(row=2, column=1, sticky="ew", padx=14, pady=6)

        self.multi_query_ent = ctk.CTkEntry(left, height=34, placeholder_text="Filter students by name / ID / course code (comma-separated IDs or search)...")

        ctk.CTkLabel(left, text="Email Type:", font=theme.font(12, "bold")).grid(row=3, column=0, sticky="w", padx=14, pady=6)
        self.etype_var = ctk.StringVar(value=EMAIL_TYPES[0])
        ctk.CTkOptionMenu(left, values=EMAIL_TYPES, variable=self.etype_var, height=34, command=lambda _v: self._preview_email()).grid(row=3, column=1, sticky="ew", padx=14, pady=6)

        ctk.CTkLabel(left, text="Subject (optional override):", font=theme.font(12, "bold")).grid(row=4, column=0, sticky="w", padx=14, pady=6)
        self.subj_ent = ctk.CTkEntry(left, height=34, placeholder_text="Leave blank to use default template subject")
        self.subj_ent.grid(row=4, column=1, sticky="ew", padx=14, pady=6)

        ctk.CTkLabel(left, text="Message Body (optional):", font=theme.font(12, "bold")).grid(row=5, column=0, sticky="nw", padx=14, pady=6)
        self.body_txt = ctk.CTkTextbox(left, height=160, fg_color=theme.BG_INPUT, border_width=1, border_color=theme.BORDER)
        self.body_txt.grid(row=5, column=1, sticky="nsew", padx=14, pady=6)
        left.grid_rowconfigure(5, weight=1)

        btns = ctk.CTkFrame(left, fg_color="transparent")
        btns.grid(row=6, column=0, columnspan=2, sticky="ew", padx=14, pady=12)
        ctk.CTkButton(btns, text="Preview Email", width=115, height=36, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._preview_email).pack(side="left")
        ctk.CTkButton(btns, text="Queue & Send Now", width=150, height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=lambda: self._enqueue_and_send(send_now=True)).pack(side="right", padx=(6, 0))
        ctk.CTkButton(btns, text="Add to Queue", width=115, height=36, fg_color=theme.BLUE, text_color="#FFFFFF", command=lambda: self._enqueue_and_send(send_now=False)).pack(side="right")

        # Right: Live Preview
        right = Card(parent)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 8), pady=8)
        right.grid_rowconfigure(2, weight=1)
        right.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(right, text="2. Email Preview", font=theme.font(15, "bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 6))
        self.prev_subj = ctk.CTkLabel(right, text="Subject: —", font=theme.font(13, "bold"), text_color=theme.PRIMARY_TEXT, wraplength=420, justify="left")
        self.prev_subj.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 8))
        self.prev_box = ctk.CTkTextbox(right, fg_color=theme.BG_SUBTLE, border_width=1, border_color=theme.BORDER)
        self.prev_box.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self._preview_email()

    def _on_target_change(self, val: str) -> None:
        self.stu_menu.grid_forget()
        self.course_menu.grid_forget()
        self.multi_query_ent.grid_forget()
        if val == "Individual Student":
            self.stu_menu.grid(row=2, column=1, sticky="ew", padx=14, pady=6)
        elif val == "Entire Course":
            self.course_menu.grid(row=2, column=1, sticky="ew", padx=14, pady=6)
        elif val == "Selected Students (Search)":
            self.multi_query_ent.grid(row=2, column=1, sticky="ew", padx=14, pady=6)

    def _resolve_target_students(self):
        mode = self.target_mode.get()
        if mode == "Individual Student":
            s = self.stu_map.get(self.stu_var.get())
            return [s] if s else []
        if mode == "Entire Course":
            cid = self.course_map.get(self.course_var.get())
            return search_students(course_id=cid, status="Active", limit=1000) if cid else []
        if mode == "Selected Students (Search)":
            q = self.multi_query_ent.get().strip()
            if "," in q:
                ids = {x.strip().upper() for x in q.split(",") if x.strip()}
                return [s for s in search_students(status="Active", limit=1000) if s.student_id.upper() in ids]
            return search_students(query=q, status="Active", limit=500)
        return search_students(status="Active", limit=2000)

    def _preview_email(self) -> None:
        sample_stu = self.stu_map.get(self.stu_var.get()) if self.stu_map else None
        subj, body = render_email_preview(
            self.etype_var.get(),
            sample_stu,
            self.subj_ent.get(),
            self.body_txt.get("1.0", "end").strip(),
        )
        self.prev_subj.configure(text=f"Subject: {subj}")
        self.prev_box.configure(state="normal")
        self.prev_box.delete("1.0", "end")
        self.prev_box.insert("1.0", body)
        self.prev_box.configure(state="disabled")

    def _enqueue_and_send(self, send_now: bool) -> None:
        students = self._resolve_target_students()
        if not students:
            self.toast.show("No matching recipient students found.", "warning")
            return
        queued, skipped = enqueue_emails_for_students(
            self.user_session,
            students=students,
            email_type=self.etype_var.get(),
            subject=self.subj_ent.get(),
            body_template=self.body_txt.get("1.0", "end").strip(),
        )
        if send_now and queued > 0:
            res = process_email_queue(self.user_session)
            msg = (
                f"Queued {queued} ({len(skipped)} skipped). "
                f"SMTP accepted: {res['accepted_by_server']} | Failed/Bounced: {res['failed']}."
            )
            self.toast.show(msg, "warning" if res["failed"] else "success")
        else:
            self.toast.show(f"Added {queued} email(s) to queue ({len(skipped)} skipped without valid email).", "info")
        self.refresh()

    # =========================================================================
    # TAB 2: QUEUE & SENDING HISTORY
    # =========================================================================
    def _build_queue_tab(self, parent) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        bar = ctk.CTkFrame(parent, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)

        self.q_filter = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(
            bar,
            values=["All", "Queued", "Sent_Accepted", "Delivered", "Bounced", "Failed"],
            variable=self.q_filter,
            width=155,
            height=32,
            command=lambda _v: self.refresh(),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(
            bar,
            text="Note: 'Sent_Accepted' = accepted by SMTP server (250 OK); 'Delivered' requires provider confirmation.",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
        ).pack(side="left")

        ctk.CTkButton(bar, text="Retry Failed", width=110, height=32, fg_color=theme.AMBER, text_color="#FFFFFF", command=self._retry_failed).pack(side="right", padx=4)
        ctk.CTkButton(bar, text="Process Pending Queue", width=165, height=32, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._process_pending).pack(side="right", padx=4)

        self.q_table = SortableTable(
            parent,
            columns=[
                ("email", "Recipient Email", 180),
                ("name", "Name", 130),
                ("type", "Type", 150),
                ("subj", "Subject", 200),
                ("status", "Status", 105),
                ("retries", "Retries", 65),
                ("err", "Server Response / Error", 240),
                ("date", "Queued At", 125),
            ],
            empty_message="Email queue is empty.",
        )
        self.q_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

    def _process_pending(self) -> None:
        res = process_email_queue(self.user_session)
        self.toast.show(f"Processed queue — Accepted: {res['accepted_by_server']}, Failed: {res['failed']}", "info" if res["failed"] == 0 else "warning")
        self.refresh()

    def _retry_failed(self) -> None:
        res = retry_failed_emails(self.user_session)
        self.toast.show(f"Retried failed — Accepted: {res['accepted_by_server']}, Failed: {res['failed']}", "info" if res["failed"] == 0 else "warning")
        self.refresh()

    # =========================================================================
    # TAB 3: SMTP & SMS CONFIG
    # =========================================================================
    def _build_smtp_tab(self, parent) -> None:
        parent.grid_columnconfigure(0, weight=1)
        cfg = load_smtp_config()

        card = Card(parent)
        card.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text="SMTP Server Configuration (Credentials Encrypted Locally via DPAPI)", font=theme.font(15, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 8))

        self.smtp_enabled = ctk.BooleanVar(value=cfg.enabled)
        ctk.CTkCheckBox(card, text="Enable Outgoing Email Sending (requires internet when sending)", variable=self.smtp_enabled, font=theme.font(12, "bold")).grid(row=1, column=0, columnspan=2, sticky="w", padx=16, pady=6)

        def _row(r: int, lbl: str, val: str, show: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(card, text=lbl, font=theme.font(12, "bold")).grid(row=r, column=0, sticky="w", padx=16, pady=5)
            e = ctk.CTkEntry(card, height=34, show=show, fg_color=theme.BG_INPUT)
            if val:
                e.insert(0, val)
            e.grid(row=r, column=1, sticky="ew", padx=16, pady=5)
            return e

        self.smtp_host = _row(2, "SMTP Host (e.g. smtp.gmail.com)", cfg.host)
        self.smtp_port = _row(3, "SMTP Port (587 TLS / 465 SSL)", str(cfg.port))
        self.smtp_user = _row(4, "SMTP Username", cfg.username)
        self.smtp_pwd = _row(5, "SMTP Password / App Password", "", show="•")
        if cfg.password_encrypted:
            self.smtp_pwd.configure(placeholder_text="(Saved encrypted — leave blank to keep existing)")
        self.smtp_sname = _row(6, "Sender Display Name", cfg.sender_name)
        self.smtp_semail = _row(7, "Sender Email Address", cfg.sender_email)

        sec_row = ctk.CTkFrame(card, fg_color="transparent")
        sec_row.grid(row=8, column=1, sticky="w", padx=16, pady=6)
        self.smtp_tls = ctk.BooleanVar(value=cfg.use_tls)
        self.smtp_ssl = ctk.BooleanVar(value=cfg.use_ssl)
        ctk.CTkCheckBox(sec_row, text="Use STARTTLS (587)", variable=self.smtp_tls).pack(side="left", padx=(0, 14))
        ctk.CTkCheckBox(sec_row, text="Use SSL (465)", variable=self.smtp_ssl).pack(side="left")

        self.smtp_status = ctk.CTkLabel(card, text="", font=theme.font(12), text_color=theme.TEXT_SECONDARY)
        self.smtp_status.grid(row=9, column=0, columnspan=2, sticky="w", padx=16, pady=4)

        b_row = ctk.CTkFrame(card, fg_color="transparent")
        b_row.grid(row=10, column=0, columnspan=2, sticky="ew", padx=16, pady=(6, 16))
        ctk.CTkButton(b_row, text="Test SMTP Connection", width=160, height=36, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._test_smtp).pack(side="left")
        ctk.CTkButton(b_row, text="Save SMTP Settings", width=155, height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self._save_smtp).pack(side="right")

        # SMS optional future integration notice
        sms_card = Card(parent)
        sms_card.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        ctk.CTkLabel(sms_card, text="SMS Gateway Integration (Optional Future Module)", font=theme.font(14, "bold")).pack(anchor="w", padx=16, pady=(12, 4))
        ctk.CTkLabel(
            sms_card,
            text="SMS sending is currently disabled. Connecting an external SMS gateway (e.g., Twilio, MSG91) requires an active provider API key and internet access; LibraryPro never simulates SMS delivery.",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            wraplength=860,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 12))

    def _collect_smtp(self) -> SMTPConfig:
        existing = load_smtp_config()
        cfg = SMTPConfig(
            enabled=self.smtp_enabled.get(),
            host=self.smtp_host.get().strip(),
            port=int(self.smtp_port.get().strip() or 587),
            use_tls=self.smtp_tls.get(),
            use_ssl=self.smtp_ssl.get(),
            username=self.smtp_user.get().strip(),
            password_encrypted=existing.password_encrypted,
            sender_name=self.smtp_sname.get().strip() or "College Library",
            sender_email=self.smtp_semail.get().strip(),
        )
        if self.smtp_pwd.get():
            cfg.password = self.smtp_pwd.get()
        return cfg

    def _test_smtp(self) -> None:
        try:
            cfg = self._collect_smtp()
            ok, msg = test_smtp_connection(cfg)
            self.smtp_status.configure(text=msg, text_color=theme.PRIMARY_TEXT if ok else theme.RED)
        except Exception as exc:
            self.smtp_status.configure(text=str(exc), text_color=theme.RED)

    def _save_smtp(self) -> None:
        try:
            cfg = self._collect_smtp()
            save_smtp_config(cfg)
            self.toast.show("SMTP settings saved securely.", "success")
            self.smtp_status.configure(text="SMTP configuration saved.", text_color=theme.PRIMARY_TEXT)
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def refresh(self) -> None:
        items = list_email_queue(status_filter=self.q_filter.get())
        self.q_table.set_rows(
            [
                (
                    q.id,
                    [
                        q.recipient_email,
                        q.recipient_name or "—",
                        q.email_type,
                        q.subject,
                        q.status,
                        q.retry_count,
                        q.last_error or ("Accepted by SMTP" if q.status == "Sent_Accepted" else "—"),
                        q.created_at.strftime("%Y-%m-%d %H:%M"),
                    ],
                )
                for q in items
            ]
        )
        self.q_table.apply_theme()
