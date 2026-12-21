"""
Main Application Shell: Sidebar Navigation (with explicit Circulation sub-items
and Today's Summary widget), Top Bar (Academic Year, Global Search, Theme Toggle,
Notification Bell, User Menu with Change Password & Logout), and View Router.
"""
from __future__ import annotations

import threading
from typing import Callable, Dict, Optional

import customtkinter as ctk

from services.backup_service import check_and_run_scheduled_backup
from services.book_service import lookup_copy_by_barcode
from services.notification_service import get_unread_count, list_notifications, mark_all_read, refresh_system_notifications
from services.report_service import get_dashboard_metrics
from services.settings_service import get_bool_setting, get_setting, list_academic_years, update_settings
from services.student_service import lookup_student_by_barcode
from ui import theme
from ui.barcodes.barcodes_view import BarcodesView
from ui.books.books_view import BooksView
from ui.circulation.circulation_views import (
    IssueBookView,
    IssueHistoryView,
    OverdueBooksView,
    RenewBookView,
    ReturnBookView,
    ReturnHistoryView,
)
from ui.components import Card, ToastManager, ask_confirm
from ui.courses.courses_view import CoursesView
from ui.dashboard.dashboard_view import DashboardView
from ui.ebooks.ebooks_view import EBooksView
from ui.email_center.email_center_view import EmailCenterView
from ui.fines.fines_view import FinesView
from ui.inventory.inventory_view import InventoryView
from ui.login.login_view import ChangePasswordDialog
from ui.reports.reports_view import ReportsView
from ui.reservations.reservations_view import ReservationsView
from ui.settings.settings_view import SettingsView
from ui.students.students_view import StudentsView
from utils.helpers import format_currency
from utils.security import UserSession


class MainShell(ctk.CTkFrame):
    def __init__(
        self,
        master,
        *,
        user_session: UserSession,
        toast: ToastManager,
        on_logout: Callable[[], None],
    ):
        super().__init__(master, fg_color=theme.BG_APP)
        self.user_session = user_session
        self.toast = toast
        self.on_logout = on_logout
        self.active_route: str = "dashboard"
        self.current_view: Optional[ctk.CTkFrame] = None
        self.nav_buttons: Dict[str, ctk.CTkButton] = {}
        self.ay_map: Dict[str, Optional[int]] = {}
        self.selected_ay_id: Optional[int] = None

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self._build_sidebar()
        self._build_topbar()

        self.content_host = ctk.CTkFrame(self, fg_color="transparent")
        self.content_host.grid(row=1, column=1, sticky="nsew", padx=18, pady=(4, 16))
        self.content_host.grid_rowconfigure(0, weight=1)
        self.content_host.grid_columnconfigure(0, weight=1)

        self._refresh_notifications_and_summary()
        self.navigate("dashboard")

        # Background scheduled backup check + periodic notification refresh
        threading.Thread(target=check_and_run_scheduled_backup, daemon=True).start()
        self.after(120_000, self._periodic_refresh)

    def _periodic_refresh(self) -> None:
        if not self.winfo_exists():
            return
        try:
            self._refresh_notifications_and_summary()
        except Exception:
            pass
        self.after(120_000, self._periodic_refresh)

    def _build_sidebar(self) -> None:
        self.sidebar = ctk.CTkFrame(
            self, width=236, fg_color=theme.BG_SIDEBAR, border_width=1, border_color=theme.BORDER, corner_radius=0
        )
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(1, weight=1)
        self.sidebar.grid_columnconfigure(0, weight=1)

        # Brand Header
        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=14, pady=(16, 10))
        icon_box = ctk.CTkFrame(brand, fg_color=theme.PRIMARY, width=38, height=38, corner_radius=10)
        icon_box.pack(side="left")
        icon_box.pack_propagate(False)
        ctk.CTkLabel(icon_box, text="📖", font=theme.font(17), text_color="#FFFFFF").place(relx=0.5, rely=0.5, anchor="center")

        btxt = ctk.CTkFrame(brand, fg_color="transparent")
        btxt.pack(side="left", padx=10)
        ctk.CTkLabel(btxt, text="LibraryPro", font=theme.font(15, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(btxt, text="College Library System", font=theme.font(10), text_color=theme.TEXT_SECONDARY).pack(anchor="w")

        # Scrollable Navigation Items
        self.nav_scroll = ctk.CTkScrollableFrame(self.sidebar, fg_color="transparent")
        self.nav_scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=4)
        self._populate_nav_items()

        # Bottom "Today's Summary" card matching screenshot
        self.summary_card = Card(self.sidebar, fg_color=theme.BG_SUBTLE, corner_radius=10)
        self.summary_card.grid(row=2, column=0, sticky="ew", padx=12, pady=(6, 12))
        ctk.CTkLabel(self.summary_card, text="Today's Summary", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=12, pady=(10, 6))

        self._sum_labels: Dict[str, ctk.CTkLabel] = {}
        for key, lbl, clr in [
            ("issued", "Books Issued", theme.PRIMARY_TEXT),
            ("reservations", "Reservations", theme.BLUE),
            ("new_members", "New Members", theme.PURPLE),
            ("overdue", "Overdue Books", theme.RED),
            ("fine", "Fine Collected", theme.TEAL),
        ]:
            row = ctk.CTkFrame(self.summary_card, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=2)
            ctk.CTkLabel(row, text=lbl, font=theme.font(11), text_color=theme.TEXT_SECONDARY).pack(side="left")
            val_lbl = ctk.CTkLabel(row, text="0", font=theme.font(11, "bold"), text_color=clr)
            val_lbl.pack(side="right")
            self._sum_labels[key] = val_lbl
        ctk.CTkFrame(self.summary_card, height=6, fg_color="transparent").pack()

    def _populate_nav_items(self) -> None:
        for w in self.nav_scroll.winfo_children():
            w.destroy()
        self.nav_buttons.clear()

        ebooks_on = get_bool_setting("enable_ebooks_module", True)

        def _add_btn(route: str, label: str, icon: str, indent: int = 0) -> None:
            btn = ctk.CTkButton(
                self.nav_scroll,
                text=f"  {icon}   {label}",
                anchor="w",
                height=34 if indent == 0 else 30,
                corner_radius=8,
                fg_color="transparent",
                hover_color=theme.BG_SUBTLE,
                text_color=theme.TEXT_PRIMARY,
                font=theme.font(12 if indent == 0 else 11, "bold" if indent == 0 else "normal"),
                command=lambda r=route: self.navigate(r),
            )
            btn.pack(fill="x", padx=(4 + indent, 4), pady=2)
            self.nav_buttons[route] = btn

        _add_btn("dashboard", "Dashboard", "🏠")
        _add_btn("catalog", "Catalog", "📚")
        _add_btn("inventory", "Accessions & Inv.", "📦")

        # Mandatory Explicit Circulation Section
        ctk.CTkLabel(
            self.nav_scroll, text="CIRCULATION", font=theme.font(10, "bold"), text_color=theme.TEXT_MUTED, anchor="w"
        ).pack(fill="x", padx=10, pady=(8, 2))
        _add_btn("issue_book", "Issue Book", "📤", indent=10)
        _add_btn("return_book", "Return Book", "📥", indent=10)
        _add_btn("renew_book", "Renew Book", "🔄", indent=10)
        _add_btn("issue_history", "Issue History", "📋", indent=10)
        _add_btn("return_history", "Return History", "📑", indent=10)
        _add_btn("overdue_books", "Overdue Books", "⏰", indent=10)

        ctk.CTkLabel(
            self.nav_scroll, text="OPERATIONS", font=theme.font(10, "bold"), text_color=theme.TEXT_MUTED, anchor="w"
        ).pack(fill="x", padx=10, pady=(8, 2))
        _add_btn("reservations", "Reservations", "🔖")
        _add_btn("students", "Members", "👥")
        _add_btn("courses", "Courses & Depts", "🎓")
        if ebooks_on:
            _add_btn("ebooks", "E-Books", "📱")
        _add_btn("fines", "Fine Management", "💳")
        _add_btn("reports", "Reports & Analytics", "📊")
        _add_btn("email_center", "Email Center", "✉")
        _add_btn("barcodes", "Barcode Printing", "🏷")
        _add_btn("settings", "System Settings", "⚙")

    def _build_topbar(self) -> None:
        self.topbar = ctk.CTkFrame(self, height=64, fg_color=theme.BG_APP, corner_radius=0)
        self.topbar.grid(row=0, column=1, sticky="ew", padx=18, pady=(10, 6))
        self.topbar.grid_columnconfigure(0, weight=1)

        # Left: Dynamic Page Title
        left = ctk.CTkFrame(self.topbar, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        self.top_title = ctk.CTkLabel(left, text="Dashboard", font=theme.font(20, "bold"), text_color=theme.TEXT_PRIMARY)
        self.top_title.pack(anchor="w")
        self.top_sub = ctk.CTkLabel(left, text="Overview of library operations and insights", font=theme.font(11), text_color=theme.TEXT_SECONDARY)
        self.top_sub.pack(anchor="w")

        # Right controls
        right = ctk.CTkFrame(self.topbar, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e")

        ctk.CTkLabel(right, text="Academic Year:", font=theme.font(11, "bold"), text_color=theme.TEXT_SECONDARY).pack(side="left", padx=(0, 6))
        self.ay_var = ctk.StringVar(value="All Years")
        self.ay_menu = ctk.CTkOptionMenu(
            right,
            values=["All Years"],
            variable=self.ay_var,
            width=125,
            height=34,
            fg_color=theme.BG_SURFACE,
            text_color=theme.TEXT_PRIMARY,
            button_color=theme.BORDER_STRONG,
            command=self._on_ay_change,
        )
        self.ay_menu.pack(side="left", padx=(0, 10))
        self._reload_academic_years()

        self.global_search = ctk.CTkEntry(
            right,
            width=235,
            height=34,
            placeholder_text="Search title, ISBN, barcode, member...",
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER,
        )
        self.global_search.pack(side="left", padx=(0, 10))
        self.global_search.bind("<Return>", lambda _e: self._run_global_search())

        self.theme_btn = ctk.CTkButton(
            right,
            text="☀ / 🌙",
            width=66,
            height=34,
            fg_color=theme.BG_SURFACE,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            hover_color=theme.BG_SUBTLE,
            command=self._toggle_theme,
        )
        self.theme_btn.pack(side="left", padx=(0, 8))

        self.notif_btn = ctk.CTkButton(
            right,
            text="🔔 0",
            width=62,
            height=34,
            fg_color=theme.BG_SURFACE,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            hover_color=theme.BG_SUBTLE,
            command=self._open_notifications,
        )
        self.notif_btn.pack(side="left", padx=(0, 10))

        # User Profile Pill
        prof = ctk.CTkFrame(right, fg_color=theme.BG_SURFACE, corner_radius=10, border_width=1, border_color=theme.BORDER)
        prof.pack(side="left")
        av = ctk.CTkFrame(prof, fg_color=theme.PRIMARY, width=30, height=30, corner_radius=15)
        av.pack(side="left", padx=(6, 8), pady=4)
        av.pack_propagate(False)
        ctk.CTkLabel(av, text=self.user_session.initials, font=theme.font(11, "bold"), text_color="#FFFFFF").place(relx=0.5, rely=0.5, anchor="center")
        utxt = ctk.CTkFrame(prof, fg_color="transparent")
        utxt.pack(side="left", padx=(0, 6))
        ctk.CTkLabel(utxt, text=self.user_session.full_name[:18], font=theme.font(11, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(utxt, text=self.user_session.role_name, font=theme.font(9), text_color=theme.TEXT_SECONDARY).pack(anchor="w")

        ctk.CTkButton(
            prof, text="🔑", width=28, height=28, fg_color="transparent", hover_color=theme.BG_SUBTLE, text_color=theme.TEXT_SECONDARY, command=self._open_change_password
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            prof, text="⎋", width=28, height=28, fg_color="transparent", hover_color=theme.RED_SOFT, text_color=theme.RED, command=self._confirm_logout
        ).pack(side="left", padx=(0, 4))

    def _reload_academic_years(self) -> None:
        years = list_academic_years()
        self.ay_map = {"All Years": None}
        current_lbl = "All Years"
        for y in years:
            self.ay_map[y.year_label] = y.id
            if y.is_current:
                current_lbl = y.year_label
        self.ay_menu.configure(values=list(self.ay_map.keys()))
        self.ay_var.set(current_lbl)
        self.selected_ay_id = self.ay_map.get(current_lbl)

    def _on_ay_change(self, val: str) -> None:
        self.selected_ay_id = self.ay_map.get(val)
        if isinstance(self.current_view, DashboardView):
            self.current_view.set_academic_year(self.selected_ay_id)

    def _run_global_search(self) -> None:
        q = self.global_search.get().strip()
        if not q:
            return
        # First check exact barcode match for book or student
        if lookup_copy_by_barcode(q):
            self.navigate("catalog")
            if isinstance(self.current_view, BooksView):
                self.current_view.scan_ent.delete(0, "end")
                self.current_view.scan_ent.insert(0, q)
                self.current_view._scan_lookup()
            return
        if lookup_student_by_barcode(q):
            self.navigate("students")
            if isinstance(self.current_view, StudentsView):
                self.current_view.search_ent.delete(0, "end")
                self.current_view.search_ent.insert(0, q)
                self.current_view.refresh()
            return
        # Fallback: search in book catalog
        self.navigate("catalog")
        if isinstance(self.current_view, BooksView):
            self.current_view.search_ent.delete(0, "end")
            self.current_view.search_ent.insert(0, q)
            self.current_view.refresh()

    def _toggle_theme(self) -> None:
        cur = ctk.get_appearance_mode().lower()
        new_mode = "dark" if cur == "light" else "light"
        self.apply_theme_mode(new_mode)
        update_settings(self.user_session, {"theme_mode": new_mode})

    def apply_theme_mode(self, mode: str) -> None:
        ctk.set_appearance_mode("Dark" if mode.lower() == "dark" else "Light")
        if self.current_view and hasattr(self.current_view, "refresh"):
            self.current_view.refresh()

    def _refresh_notifications_and_summary(self) -> None:
        refresh_system_notifications()
        unread = get_unread_count()
        self.notif_btn.configure(
            text=f"🔔 {unread}",
            text_color=theme.RED if unread > 0 else theme.TEXT_PRIMARY,
        )
        m = get_dashboard_metrics(self.selected_ay_id)
        curr = get_setting("currency_symbol", "₹")
        td = m["today"]
        self._sum_labels["issued"].configure(text=str(td["issued"]))
        self._sum_labels["reservations"].configure(text=str(td["reservations"]))
        self._sum_labels["new_members"].configure(text=str(td["new_members"]))
        self._sum_labels["overdue"].configure(text=str(td["overdue"]))
        self._sum_labels["fine"].configure(text=format_currency(td["fine_collected"], curr))

    def _open_notifications(self) -> None:
        NotificationsDialog(self.winfo_toplevel(), on_closed=self._refresh_notifications_and_summary)

    def _open_change_password(self) -> None:
        ChangePasswordDialog(
            self.winfo_toplevel(),
            self.user_session,
            on_success=lambda: self.toast.show("Password updated successfully.", "success"),
        )

    def _confirm_logout(self) -> None:
        if ask_confirm(self.winfo_toplevel(), "Sign Out", f"Sign out of LibraryPro ({self.user_session.username})?", confirm_text="Sign Out"):
            self.on_logout()

    def _on_settings_saved(self) -> None:
        self._reload_academic_years()
        self._populate_nav_items()
        self._highlight_nav(self.active_route)

    def _highlight_nav(self, route: str) -> None:
        for r, btn in self.nav_buttons.items():
            if r == route:
                btn.configure(fg_color=theme.PRIMARY_SOFT, text_color=theme.PRIMARY_TEXT)
            else:
                btn.configure(fg_color="transparent", text_color=theme.TEXT_PRIMARY)

    def navigate(self, route: str, params: Optional[dict] = None) -> None:
        params = params or {}
        self.active_route = route
        self._highlight_nav(route)

        titles = {
            "dashboard": ("Dashboard", "Overview of library operations and insights"),
            "catalog": ("Book Catalogue", "Titles, physical copies, course collections & access policies"),
            "inventory": ("Acquisitions & Inventory", "Suppliers, invoices, stock verification & disposal"),
            "issue_book": ("Issue Book", "Circulation desk — scan member & book barcodes"),
            "return_book": ("Return Book", "Circulation desk — calculate overdue days & fines"),
            "renew_book": ("Renew Book", "Extend active book loan due dates"),
            "issue_history": ("Issue History", "All book issue transactions"),
            "return_history": ("Return History", "Completed returns and fine assessments"),
            "overdue_books": ("Overdue Books", "Active overdue loans requiring follow-up"),
            "reservations": ("Reservations", "Book reservations and waiting queue"),
            "students": ("Members & Students", "Student directory, barcodes & library ID cards"),
            "courses": ("Courses & Departments", "Academic courses, semesters & borrowing rules"),
            "ebooks": ("E-Books", "Local digital library catalogue"),
            "fines": ("Fine Management", "Fines, payments & receipts"),
            "reports": ("Reports & Analytics", "Student-wise, course-wise & central reports"),
            "email_center": ("Email Center", "Notifications, email queue & SMTP settings"),
            "barcodes": ("Barcode Printing", "Scan barcodes & print Code 128 label sheets"),
            "settings": ("System Settings", "College config, users, backups & database"),
        }
        t, sub = titles.get(route, ("LibraryPro", ""))
        self.top_title.configure(text=t)
        self.top_sub.configure(text=sub)

        if self.current_view is not None:
            self.current_view.destroy()
            self.current_view = None

        if route == "dashboard":
            view = DashboardView(self.content_host, on_navigate=self.navigate, academic_year_id=self.selected_ay_id)
        elif route == "catalog":
            view = BooksView(self.content_host, user_session=self.user_session, toast=self.toast, open_add=bool(params.get("open_add")))
        elif route == "inventory":
            view = InventoryView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "issue_book":
            view = IssueBookView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "return_book":
            view = ReturnBookView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "renew_book":
            view = RenewBookView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "issue_history":
            view = IssueHistoryView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "return_history":
            view = ReturnHistoryView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "overdue_books":
            view = OverdueBooksView(self.content_host, user_session=self.user_session, toast=self.toast, on_open_return=lambda: self.navigate("return_book"))
        elif route == "reservations":
            view = ReservationsView(self.content_host, user_session=self.user_session, toast=self.toast, open_add=bool(params.get("open_add")))
        elif route == "students":
            view = StudentsView(self.content_host, user_session=self.user_session, toast=self.toast, open_add=bool(params.get("open_add")))
        elif route == "courses":
            view = CoursesView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "ebooks":
            view = EBooksView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "fines":
            view = FinesView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "reports":
            view = ReportsView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "email_center":
            view = EmailCenterView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "barcodes":
            view = BarcodesView(self.content_host, user_session=self.user_session, toast=self.toast)
        elif route == "settings":
            view = SettingsView(
                self.content_host,
                user_session=self.user_session,
                toast=self.toast,
                on_theme_change=self.apply_theme_mode,
                on_settings_saved=self._on_settings_saved,
                initial_tab=str(params.get("tab", "general")),
            )
        else:
            view = DashboardView(self.content_host, on_navigate=self.navigate, academic_year_id=self.selected_ay_id)

        self.current_view = view
        self.current_view.grid(row=0, column=0, sticky="nsew")
        self._refresh_notifications_and_summary()


class NotificationsDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_closed: Callable[[], None]):
        super().__init__(parent)
        self._on_closed = on_closed
        self.title("LibraryPro Notifications")
        self.geometry("520x440")
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(14, 8))
        ctk.CTkLabel(hdr, text="System Alerts & Notifications", font=theme.font(16, "bold")).pack(side="left")
        ctk.CTkButton(hdr, text="Mark All Read", width=110, height=30, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._mark_read).pack(side="right")

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        items = list_notifications()
        if not items:
            ctk.CTkLabel(scroll, text="No alerts right now.", font=theme.font(13), text_color=theme.TEXT_MUTED).pack(pady=40)
        else:
            for n in items:
                c = Card(scroll, fg_color=theme.BG_SUBTLE if n.is_read else theme.PRIMARY_SOFT)
                c.pack(fill="x", pady=4, padx=4)
                ctk.CTkLabel(c, text=f"{n.title} ({n.created_at.strftime('%d %b %H:%M')})", font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w", padx=12, pady=(8, 2))
                ctk.CTkLabel(c, text=n.message, font=theme.font(11), text_color=theme.TEXT_SECONDARY, wraplength=450, justify="left").pack(anchor="w", padx=12, pady=(0, 8))

    def _mark_read(self) -> None:
        mark_all_read()
        self._on_closed()
        self.destroy()
