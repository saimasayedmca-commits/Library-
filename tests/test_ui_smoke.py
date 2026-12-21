"""UI smoke test verifying all screens instantiate cleanly inside MainShell."""
from __future__ import annotations

import customtkinter as ctk

from ui.components import ToastManager
from ui.main_window import MainShell


def test_main_shell_and_all_routes_smoke(isolated_env):
    root = ctk.CTk()
    root.withdraw()
    try:
        toast = ToastManager(root)
        shell = MainShell(root, user_session=isolated_env["admin"], toast=toast, on_logout=lambda: None)
        routes = [
            "dashboard",
            "catalog",
            "inventory",
            "issue_book",
            "return_book",
            "renew_book",
            "issue_history",
            "return_history",
            "overdue_books",
            "reservations",
            "students",
            "courses",
            "ebooks",
            "fines",
            "reports",
            "email_center",
            "barcodes",
            "settings",
        ]
        for r in routes:
            shell.navigate(r)
            root.update_idletasks()
        assert shell.active_route == "settings"
    finally:
        root.destroy()
