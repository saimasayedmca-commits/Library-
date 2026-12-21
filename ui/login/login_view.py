"""
Librarian & Administrator Login Screen and Change Password Modal.
No student login exists.
"""
from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from services.auth_service import authenticate_user, change_password
from services.settings_service import get_setting
from ui import theme
from ui.components import Card
from utils.security import UserSession


class LoginView(ctk.CTkFrame):
    def __init__(self, master, *, on_login: Callable[[UserSession], None], on_db_settings: Callable[[], None]):
        super().__init__(master, fg_color=theme.BG_APP)
        self._on_login = on_login
        self._on_db_settings = on_db_settings

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        card = Card(self, width=420)
        card.grid(row=0, column=0, padx=24, pady=24)

        # Brand badge
        brand = ctk.CTkFrame(card, fg_color="transparent")
        brand.pack(fill="x", padx=28, pady=(26, 8))
        badge = ctk.CTkFrame(brand, fg_color=theme.PRIMARY, width=44, height=44, corner_radius=10)
        badge.pack(side="left")
        badge.pack_propagate(False)
        ctk.CTkLabel(badge, text="LP", font=theme.font(17, "bold"), text_color="#FFFFFF").place(relx=0.5, rely=0.5, anchor="center")

        title_box = ctk.CTkFrame(brand, fg_color="transparent")
        title_box.pack(side="left", padx=12)
        ctk.CTkLabel(title_box, text="LibraryPro", font=theme.font(20, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w")
        try:
            college = get_setting("college_name", "College Library Management System")
        except Exception:
            college = "College Library Management System"
        ctk.CTkLabel(title_box, text=college[:42], font=theme.font(11), text_color=theme.TEXT_SECONDARY).pack(anchor="w")

        ctk.CTkLabel(
            card,
            text="Librarian & Administrator Sign In",
            font=theme.font(14, "bold"),
            text_color=theme.TEXT_PRIMARY,
        ).pack(anchor="w", padx=28, pady=(12, 2))
        ctk.CTkLabel(
            card,
            text="Authorized library staff access only (local MySQL database).",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
        ).pack(anchor="w", padx=28, pady=(0, 14))

        ctk.CTkLabel(card, text="Username", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=28)
        self.user_ent = ctk.CTkEntry(card, height=38, width=360, fg_color=theme.BG_INPUT, border_color=theme.BORDER, placeholder_text="Enter username")
        self.user_ent.pack(padx=28, pady=(4, 12))

        ctk.CTkLabel(card, text="Password", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=28)
        self.pwd_ent = ctk.CTkEntry(card, height=38, width=360, fg_color=theme.BG_INPUT, border_color=theme.BORDER, placeholder_text="Enter password", show="•")
        self.pwd_ent.pack(padx=28, pady=(4, 8))
        self.pwd_ent.bind("<Return>", lambda _e: self._submit())
        self.user_ent.bind("<Return>", lambda _e: self.pwd_ent.focus_set())

        self.err_lbl = ctk.CTkLabel(card, text="", font=theme.font(12), text_color=theme.RED, wraplength=360, justify="left")
        self.err_lbl.pack(anchor="w", padx=28, pady=(2, 8))

        ctk.CTkButton(
            card,
            text="Sign In",
            height=40,
            width=360,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(14, "bold"),
            command=self._submit,
        ).pack(padx=28, pady=(4, 14))

        footer = ctk.CTkFrame(card, fg_color="transparent")
        footer.pack(fill="x", padx=28, pady=(0, 20))
        ctk.CTkButton(
            footer,
            text="Configure Local MySQL Connection",
            height=28,
            fg_color="transparent",
            hover_color=theme.BG_SUBTLE,
            text_color=theme.TEXT_SECONDARY,
            font=theme.font(11),
            command=self._on_db_settings,
        ).pack(side="left")

        self.after(100, self.user_ent.focus_set)

    def _submit(self):
        self.err_lbl.configure(text="")
        try:
            session = authenticate_user(self.user_ent.get(), self.pwd_ent.get())
            self._on_login(session)
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))


class ChangePasswordDialog(ctk.CTkToplevel):
    def __init__(self, parent, user_session: UserSession, on_success: Callable[[], None]):
        super().__init__(parent)
        self._session = user_session
        self._on_success = on_success
        self.title("Change Password")
        self.geometry("400x310")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Change Password", font=theme.font(17, "bold"), text_color=theme.TEXT_PRIMARY).pack(
            anchor="w", padx=22, pady=(18, 10)
        )

        self.cur_pwd = ctk.CTkEntry(self, height=36, placeholder_text="Current Password", show="•", fg_color=theme.BG_INPUT)
        self.cur_pwd.pack(fill="x", padx=22, pady=6)
        self.new_pwd = ctk.CTkEntry(self, height=36, placeholder_text="New Password (8+ chars, letters + digits)", show="•", fg_color=theme.BG_INPUT)
        self.new_pwd.pack(fill="x", padx=22, pady=6)
        self.cnf_pwd = ctk.CTkEntry(self, height=36, placeholder_text="Confirm New Password", show="•", fg_color=theme.BG_INPUT)
        self.cnf_pwd.pack(fill="x", padx=22, pady=6)

        self.msg_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED, wraplength=350)
        self.msg_lbl.pack(anchor="w", padx=22, pady=4)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=(10, 18), side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Update Password", width=140, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        if self.new_pwd.get() != self.cnf_pwd.get():
            self.msg_lbl.configure(text="New passwords do not match.")
            return
        try:
            change_password(self._session, self.cur_pwd.get(), self.new_pwd.get())
            self._on_success()
            self.destroy()
        except Exception as exc:
            self.msg_lbl.configure(text=str(exc))
