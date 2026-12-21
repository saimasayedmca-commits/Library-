"""
First-run MySQL Database Configuration & Administrator Account Setup Wizard.
Never hardcodes production passwords; protects credentials via Windows DPAPI.
"""
from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from config import DEFAULT_DB_HOST, DEFAULT_DB_NAME, DEFAULT_DB_PORT, MySQLConfig, load_mysql_config, save_mysql_config
from database.connection import init_engine, test_mysql_server_connection
from database.migrations.schema_manager import initialize_schema_and_seed
from services.auth_service import create_first_run_admin, needs_first_run_admin
from ui import theme
from ui.components import Card


class FirstRunSetupView(ctk.CTkFrame):
    """Two-step first-run onboarding: (1) Local MySQL Setup -> (2) Create Initial Admin."""

    def __init__(self, master, *, start_step: int = 1, on_complete: Callable[[], None]):
        super().__init__(master, fg_color=theme.BG_APP)
        self._on_complete = on_complete
        self._step = start_step

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.card = Card(self, width=520)
        self.card.grid(row=0, column=0, padx=24, pady=24)

        self._render_step()

    def _clear_card(self):
        for w in self.card.winfo_children():
            w.destroy()

    def _render_step(self):
        self._clear_card()
        if self._step == 1:
            self._build_mysql_step()
        else:
            self._build_admin_step()

    def _build_mysql_step(self):
        cfg = load_mysql_config()

        hdr = ctk.CTkFrame(self.card, fg_color="transparent")
        hdr.pack(fill="x", padx=28, pady=(24, 10))
        ctk.CTkLabel(hdr, text="LibraryPro — Local MySQL Setup", font=theme.font(20, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(
            hdr,
            text="Connect to your local MySQL 8.0 Server (127.0.0.1:3306). Credentials are encrypted locally using Windows DPAPI.",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            wraplength=460,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        form = ctk.CTkFrame(self.card, fg_color="transparent")
        form.pack(fill="x", padx=28, pady=8)
        form.grid_columnconfigure(1, weight=1)

        def _row(r: int, label: str, default: str, show: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(form, text=label, font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(
                row=r, column=0, sticky="w", pady=6, padx=(0, 14)
            )
            entry = ctk.CTkEntry(form, height=36, fg_color=theme.BG_INPUT, border_color=theme.BORDER, show=show)
            entry.insert(0, default)
            entry.grid(row=r, column=1, sticky="ew", pady=6)
            return entry

        self.host_ent = _row(0, "MySQL Host", cfg.host or DEFAULT_DB_HOST)
        self.port_ent = _row(1, "Port", str(cfg.port or DEFAULT_DB_PORT))
        self.db_ent = _row(2, "Database Name", cfg.database or DEFAULT_DB_NAME)
        self.user_ent = _row(3, "MySQL Username", cfg.username or "root")
        self.pwd_ent = _row(4, "MySQL Password", "", show="•")

        self.status_lbl = ctk.CTkLabel(
            self.card, text="", font=theme.font(12), text_color=theme.TEXT_SECONDARY, wraplength=460, justify="left"
        )
        self.status_lbl.pack(fill="x", padx=28, pady=(8, 4))

        btns = ctk.CTkFrame(self.card, fg_color="transparent")
        btns.pack(fill="x", padx=28, pady=(12, 24))

        ctk.CTkButton(
            btns,
            text="Test Connection",
            height=38,
            fg_color=theme.BG_SUBTLE,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_STRONG,
            hover_color=theme.BORDER,
            command=self._test_mysql,
        ).pack(side="left")

        ctk.CTkButton(
            btns,
            text="Save & Initialize Database",
            height=38,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(13, "bold"),
            command=self._save_and_init_mysql,
        ).pack(side="right")

    def _collect_cfg(self) -> MySQLConfig:
        host = self.host_ent.get().strip() or DEFAULT_DB_HOST
        port = int(self.port_ent.get().strip() or DEFAULT_DB_PORT)
        db = self.db_ent.get().strip() or DEFAULT_DB_NAME
        user = self.user_ent.get().strip()
        pwd = self.pwd_ent.get()
        cfg = MySQLConfig(host=host, port=port, database=db, username=user)
        cfg.password = pwd
        return cfg

    def _test_mysql(self):
        try:
            cfg = self._collect_cfg()
            ok, msg = test_mysql_server_connection(cfg)
            self.status_lbl.configure(text=msg, text_color=theme.PRIMARY_TEXT if ok else theme.RED)
        except Exception as exc:
            self.status_lbl.configure(text=str(exc), text_color=theme.RED)

    def _save_and_init_mysql(self):
        try:
            cfg = self._collect_cfg()
            ok, msg = test_mysql_server_connection(cfg)
            if not ok:
                self.status_lbl.configure(text=msg, text_color=theme.RED)
                return
            save_mysql_config(cfg)
            init_engine(cfg=cfg)
            initialize_schema_and_seed()
            if needs_first_run_admin():
                self._step = 2
                self._render_step()
            else:
                self._on_complete()
        except Exception as exc:
            self.status_lbl.configure(text=f"Initialization failed: {exc}", text_color=theme.RED)

    def _build_admin_step(self):
        hdr = ctk.CTkFrame(self.card, fg_color="transparent")
        hdr.pack(fill="x", padx=28, pady=(24, 10))
        ctk.CTkLabel(hdr, text="Create Administrator Account", font=theme.font(20, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(
            hdr,
            text="First-run security setup: create the primary LibraryPro Administrator account. Minimum 8 characters including letters and numbers.",
            font=theme.font(12),
            text_color=theme.TEXT_SECONDARY,
            wraplength=460,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        form = ctk.CTkFrame(self.card, fg_color="transparent")
        form.pack(fill="x", padx=28, pady=8)
        form.grid_columnconfigure(1, weight=1)

        def _row(r: int, label: str, placeholder: str = "", show: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(form, text=label, font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).grid(
                row=r, column=0, sticky="w", pady=6, padx=(0, 14)
            )
            entry = ctk.CTkEntry(
                form, height=36, fg_color=theme.BG_INPUT, border_color=theme.BORDER, placeholder_text=placeholder, show=show
            )
            entry.grid(row=r, column=1, sticky="ew", pady=6)
            return entry

        self.adm_user = _row(0, "Username", "e.g., admin")
        self.adm_name = _row(1, "Full Name", "e.g., Chief Librarian")
        self.adm_email = _row(2, "Email (Optional)", "librarian@college.edu")
        self.adm_pwd = _row(3, "Password", "Min 8 chars (letters + digits)", show="•")
        self.adm_pwd2 = _row(4, "Confirm Password", "Re-enter password", show="•")

        self.adm_err = ctk.CTkLabel(self.card, text="", font=theme.font(12), text_color=theme.RED, wraplength=460)
        self.adm_err.pack(fill="x", padx=28, pady=(6, 4))

        btns = ctk.CTkFrame(self.card, fg_color="transparent")
        btns.pack(fill="x", padx=28, pady=(12, 24))
        ctk.CTkButton(
            btns,
            text="← Database Setup",
            height=38,
            fg_color=theme.BG_SUBTLE,
            text_color=theme.TEXT_PRIMARY,
            hover_color=theme.BORDER,
            command=lambda: (setattr(self, "_step", 1), self._render_step()),
        ).pack(side="left")
        ctk.CTkButton(
            btns,
            text="Create Admin & Continue",
            height=38,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(13, "bold"),
            command=self._create_admin,
        ).pack(side="right")

    def _create_admin(self):
        p1 = self.adm_pwd.get()
        p2 = self.adm_pwd2.get()
        if p1 != p2:
            self.adm_err.configure(text="Passwords do not match.")
            return
        try:
            create_first_run_admin(
                username=self.adm_user.get(),
                full_name=self.adm_name.get(),
                email=self.adm_email.get(),
                password=p1,
            )
            self._on_complete()
        except Exception as exc:
            self.adm_err.configure(text=str(exc))
