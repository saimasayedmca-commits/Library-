"""
LibraryPro — College Library Management System Entry Point.
Handles DPI awareness on Windows, local MySQL configuration check,
schema initialization, first-run administrator onboarding, and main UI launch.
"""
from __future__ import annotations

import ctypes
import sys

import customtkinter as ctk

from config import load_mysql_config
from database.connection import init_engine, test_mysql_server_connection
from database.migrations.schema_manager import initialize_schema_and_seed
from services.auth_service import needs_first_run_admin
from services.settings_service import get_setting
from ui import theme
from ui.components import ToastManager
from ui.login.login_view import LoginView
from ui.login.setup_wizard import FirstRunSetupView
from ui.main_window import MainShell
from utils.helpers import get_logger
from utils.security import UserSession

logger = get_logger("LibraryProMain")


class LibraryProApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("LibraryPro — College Library Management System")
        self.geometry("1380x840")
        self.minsize(1160, 700)
        self.configure(fg_color=theme.BG_APP)

        ctk.set_appearance_mode("Light")
        ctk.set_default_color_theme("green")

        self.toast = ToastManager(self)
        self._active_frame: ctk.CTkFrame | None = None

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._boot()

    def _set_screen(self, frame: ctk.CTkFrame) -> None:
        if self._active_frame is not None:
            self._active_frame.destroy()
        self._active_frame = frame
        self._active_frame.grid(row=0, column=0, sticky="nsew")

    def _boot(self) -> None:
        cfg = load_mysql_config()
        if not cfg.is_configured():
            self._show_setup(step=1)
            return

        ok, msg = test_mysql_server_connection(cfg)
        if not ok:
            logger.error("MySQL startup check failed: %s", msg)
            self._show_setup(step=1)
            self.toast.show(msg, "error", duration_ms=6000)
            return

        try:
            init_engine(cfg=cfg)
            initialize_schema_and_seed()
            mode = get_setting("theme_mode", "light")
            ctk.set_appearance_mode("Dark" if mode.lower() == "dark" else "Light")

            if needs_first_run_admin():
                self._show_setup(step=2)
            else:
                self._show_login()
        except Exception as exc:
            logger.exception("Initialization failed")
            self._show_setup(step=1)
            self.toast.show(f"Database initialization error: {exc}", "error", duration_ms=6000)

    def _show_setup(self, step: int = 1) -> None:
        self._set_screen(FirstRunSetupView(self, start_step=step, on_complete=self._boot))

    def _show_login(self) -> None:
        self._set_screen(
            LoginView(
                self,
                on_login=self._on_authenticated,
                on_db_settings=lambda: self._show_setup(step=1),
            )
        )

    def _on_authenticated(self, session: UserSession) -> None:
        self._set_screen(MainShell(self, user_session=session, toast=self.toast, on_logout=self._show_login))


def main() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = LibraryProApp()
    app.mainloop()


if __name__ == "__main__":
    main()
