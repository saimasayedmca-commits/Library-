"""
System Settings, Academic Years, Users & Role Permissions, Backup & Restore,
Audit Logs, and Local MySQL Database Information Screen.
"""
from __future__ import annotations

import json
import os
from datetime import date
from tkinter import filedialog
from typing import Callable, Dict, Optional

import customtkinter as ctk

from config import get_app_data_dir, load_mysql_config
from database.connection import get_engine
from database.migrations.schema_manager import export_mysql_ddl
from services.auth_service import (
    create_user,
    list_audit_logs,
    list_login_activity,
    list_roles,
    list_users,
    reset_user_password,
    toggle_user_active,
    update_role_permissions,
)
from services.backup_service import create_backup, get_backup_directory, list_backups, restore_backup, verify_backup_file
from services.settings_service import (
    create_academic_year,
    get_all_settings,
    list_academic_years,
    set_current_academic_year,
    update_settings,
)
from ui import theme
from ui.components import Card, PageHeader, SortableTable, ask_confirm
from utils.security import UserSession


class SettingsView(ctk.CTkFrame):
    def __init__(
        self,
        master,
        *,
        user_session: UserSession,
        toast,
        on_theme_change: Callable[[str], None],
        on_settings_saved: Callable[[], None],
        initial_tab: str = "general",
    ):
        super().__init__(master, fg_color="transparent")
        self.user_session = user_session
        self.toast = toast
        self.on_theme_change = on_theme_change
        self.on_settings_saved = on_settings_saved

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        PageHeader(
            self,
            "System Settings & Administration",
            "Configure college branding, rules, academic years, librarian accounts, backups, and MySQL info",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 12))

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=theme.BG_SURFACE,
            segmented_button_fg_color=theme.BG_SUBTLE,
            segmented_button_selected_color=theme.PRIMARY,
        )
        self.tabs.grid(row=1, column=0, sticky="nsew")

        t_gen = self.tabs.add("General & Rules")
        t_ay = self.tabs.add("Academic Years")
        t_usr = self.tabs.add("Users & Roles")
        t_bk = self.tabs.add("Backup & Database")
        t_aud = self.tabs.add("Audit & Login Logs")

        self._build_general_tab(t_gen)
        self._build_ay_tab(t_ay)
        self._build_users_tab(t_usr)
        self._build_backup_tab(t_bk)
        self._build_audit_tab(t_aud)

        if initial_tab == "audit":
            self.tabs.set("Audit & Login Logs")
        elif initial_tab == "backup":
            self.tabs.set("Backup & Database")
        self.refresh()

    # =========================================================================
    # TAB 1: GENERAL, RULES, THEME, PRINTER
    # =========================================================================
    def _build_general_tab(self, parent) -> None:
        parent.grid_rowconfigure(0, weight=1)
        parent.grid_columnconfigure(0, weight=1)
        scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        scroll.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        scroll.grid_columnconfigure(1, weight=1)

        s = get_all_settings()

        def _ent(r: int, lbl: str, key: str, default: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(scroll, text=lbl, font=theme.font(12, "bold")).grid(row=r, column=0, sticky="w", padx=12, pady=6)
            e = ctk.CTkEntry(scroll, height=34, fg_color=theme.BG_INPUT)
            e.insert(0, s.get(key, default))
            e.grid(row=r, column=1, sticky="ew", padx=12, pady=6)
            return e

        self.s_college = _ent(0, "College Name", "college_name", "College Name")
        self.s_library = _ent(1, "Library Name", "library_name", "Central Library")
        self.s_logo = _ent(2, "College Logo Path", "college_logo_path", "")
        ctk.CTkButton(scroll, text="Browse", width=85, height=32, command=self._browse_logo).grid(row=2, column=2, padx=(0, 12))

        self.s_curr = _ent(3, "Currency Symbol", "currency_symbol", "₹")
        self.s_fine = _ent(4, "Default Fine Per Day", "default_fine_per_day", "2.00")
        self.s_res_hrs = _ent(5, "Reservation Hold Expiry (Hours)", "reservation_expiry_hours", "48")
        self.s_bc_book = _ent(6, "Book Barcode Prefix", "barcode_prefix_book", "LPB")
        self.s_bc_stu = _ent(7, "Student Barcode Prefix", "barcode_prefix_student", "LPS")
        self.s_printer = _ent(8, "Default Printer Name", "printer_name", "")

        ctk.CTkLabel(scroll, text="Theme Mode", font=theme.font(12, "bold")).grid(row=9, column=0, sticky="w", padx=12, pady=6)
        self.theme_var = ctk.StringVar(value=s.get("theme_mode", "light").capitalize())
        ctk.CTkOptionMenu(scroll, values=["Light", "Dark"], variable=self.theme_var, height=34).grid(row=9, column=1, sticky="w", padx=12, pady=6)

        self.partial_fine_var = ctk.BooleanVar(value=s.get("allow_partial_fine_payment", "true").lower() == "true")
        ctk.CTkCheckBox(scroll, text="Allow Partial Fine Payments", variable=self.partial_fine_var).grid(row=10, column=1, sticky="w", padx=12, pady=6)

        self.ebooks_var = ctk.BooleanVar(value=s.get("enable_ebooks_module", "true").lower() == "true")
        ctk.CTkCheckBox(scroll, text="Enable E-Books Catalogue Module", variable=self.ebooks_var).grid(row=11, column=1, sticky="w", padx=12, pady=6)

        ctk.CTkButton(
            scroll,
            text="Save General Settings",
            height=40,
            width=180,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            font=theme.font(13, "bold"),
            command=self._save_general,
        ).grid(row=12, column=1, sticky="w", padx=12, pady=16)

    def _browse_logo(self) -> None:
        f = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg")])
        if f:
            self.s_logo.delete(0, "end")
            self.s_logo.insert(0, f)

    def _save_general(self) -> None:
        try:
            mode = self.theme_var.get().lower()
            update_settings(
                self.user_session,
                {
                    "college_name": self.s_college.get().strip(),
                    "library_name": self.s_library.get().strip(),
                    "college_logo_path": self.s_logo.get().strip(),
                    "currency_symbol": self.s_curr.get().strip() or "₹",
                    "default_fine_per_day": self.s_fine.get().strip() or "2.00",
                    "reservation_expiry_hours": self.s_res_hrs.get().strip() or "48",
                    "barcode_prefix_book": self.s_bc_book.get().strip() or "LPB",
                    "barcode_prefix_student": self.s_bc_stu.get().strip() or "LPS",
                    "printer_name": self.s_printer.get().strip(),
                    "theme_mode": mode,
                    "allow_partial_fine_payment": self.partial_fine_var.get(),
                    "enable_ebooks_module": self.ebooks_var.get(),
                },
            )
            self.on_theme_change(mode)
            self.on_settings_saved()
            self.toast.show("Settings saved.", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")

    # =========================================================================
    # TAB 2: ACADEMIC YEARS
    # =========================================================================
    def _build_ay_tab(self, parent) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        bar = Card(parent)
        bar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        r = ctk.CTkFrame(bar, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        self.ay_lbl = ctk.CTkEntry(r, width=120, height=32, placeholder_text="2027-28")
        self.ay_lbl.pack(side="left", padx=4)
        self.ay_start = ctk.CTkEntry(r, width=115, height=32, placeholder_text="Start YYYY-MM-DD")
        self.ay_start.pack(side="left", padx=4)
        self.ay_end = ctk.CTkEntry(r, width=115, height=32, placeholder_text="End YYYY-MM-DD")
        self.ay_end.pack(side="left", padx=4)
        ctk.CTkButton(r, text="+ Add Academic Year", width=150, height=32, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._add_ay).pack(side="left", padx=6)
        ctk.CTkButton(r, text="Set Selected Current", width=155, height=32, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._set_current_ay).pack(side="right")

        self.ay_table = SortableTable(
            parent,
            columns=[("lbl", "Academic Year", 140), ("start", "Start Date", 120), ("end", "End Date", 120), ("cur", "Current?", 100)],
            empty_message="No academic years defined.",
        )
        self.ay_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

    def _add_ay(self) -> None:
        try:
            create_academic_year(self.user_session, self.ay_lbl.get(), self.ay_start.get(), self.ay_end.get(), is_current=False)
            self.toast.show("Academic year added.", "success")
            self.refresh()
            self.on_settings_saved()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _set_current_ay(self) -> None:
        ay_id = self.ay_table.get_selected_payload()
        if not ay_id:
            self.toast.show("Select an academic year row first.", "warning")
            return
        try:
            set_current_academic_year(self.user_session, ay_id)
            self.toast.show("Current academic year updated.", "success")
            self.refresh()
            self.on_settings_saved()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    # =========================================================================
    # TAB 3: USERS & ROLES
    # =========================================================================
    def _build_users_tab(self, parent) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        bar = ctk.CTkFrame(parent, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        ctk.CTkButton(bar, text="+ Add Librarian / Staff", height=34, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._open_add_user).pack(side="left", padx=4)
        ctk.CTkButton(bar, text="Toggle Active", height=34, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._toggle_user).pack(side="left", padx=4)
        ctk.CTkButton(bar, text="Reset Password", height=34, fg_color=theme.AMBER, text_color="#FFFFFF", command=self._reset_pwd).pack(side="left", padx=4)
        ctk.CTkButton(bar, text="Role Permissions", height=34, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._open_role_perms).pack(side="right", padx=4)

        self.users_table = SortableTable(
            parent,
            columns=[("user", "Username", 120), ("name", "Full Name", 180), ("role", "Role", 130), ("email", "Email", 180), ("last", "Last Login", 135), ("status", "Status", 80)],
            empty_message="No users found.",
        )
        self.users_table.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

    def _open_add_user(self) -> None:
        AddUserDialog(self.winfo_toplevel(), user_session=self.user_session, on_saved=self.refresh, toast=self.toast)

    def _toggle_user(self) -> None:
        uid = self.users_table.get_selected_payload()
        if not uid:
            return
        users = {u.id: u for u in list_users()}
        u = users.get(uid)
        if not u:
            return
        try:
            toggle_user_active(self.user_session, uid, not u.is_active)
            self.toast.show(f"Updated status for {u.username}.", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _reset_pwd(self) -> None:
        uid = self.users_table.get_selected_payload()
        if not uid:
            self.toast.show("Select a user first.", "warning")
            return
        dlg = ctk.CTkInputDialog(text="Enter new password (8+ chars, letters + digits):", title="Reset User Password")
        new_p = dlg.get_input()
        if not new_p:
            return
        try:
            reset_user_password(self.user_session, uid, new_p)
            self.toast.show("Password reset.", "success")
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _open_role_perms(self) -> None:
        RolePermissionsDialog(self.winfo_toplevel(), user_session=self.user_session, toast=self.toast)

    # =========================================================================
    # TAB 4: BACKUP, RESTORE & MYSQL DATABASE INFO
    # =========================================================================
    def _build_backup_tab(self, parent) -> None:
        parent.grid_rowconfigure(2, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        s = get_all_settings()
        cfg = load_mysql_config()
        eng = get_engine()

        info_card = Card(parent)
        info_card.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        ctk.CTkLabel(info_card, text="Local Database & Backup Configuration", font=theme.font(14, "bold")).pack(anchor="w", padx=14, pady=(10, 4))
        db_txt = (
            f"Engine: {eng.dialect.name.upper()}  |  Host: {cfg.host}:{cfg.port}  |  Database: {cfg.database}  |  "
            f"AppData: {get_app_data_dir()}\nLast Backup: {s.get('last_backup_at') or 'Never'}"
        )
        self.db_info_lbl = ctk.CTkLabel(info_card, text=db_txt, font=theme.font(11), text_color=theme.TEXT_SECONDARY, justify="left")
        self.db_info_lbl.pack(anchor="w", padx=14, pady=(0, 8))

        bk_row = ctk.CTkFrame(info_card, fg_color="transparent")
        bk_row.pack(fill="x", padx=14, pady=(0, 10))
        ctk.CTkLabel(bk_row, text="Backup Folder:", font=theme.font(12, "bold")).pack(side="left", padx=(0, 6))
        self.bk_dir_ent = ctk.CTkEntry(bk_row, width=320, height=32)
        self.bk_dir_ent.insert(0, str(get_backup_directory()))
        self.bk_dir_ent.pack(side="left", padx=(0, 6))
        ctk.CTkButton(bk_row, text="Change Folder", width=110, height=32, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._choose_bk_dir).pack(side="left", padx=4)

        self.auto_bk_var = ctk.BooleanVar(value=s.get("auto_backup_enabled", "true").lower() == "true")
        ctk.CTkCheckBox(bk_row, text="Auto-Backup Every", variable=self.auto_bk_var).pack(side="left", padx=(14, 4))
        self.auto_bk_hrs = ctk.CTkEntry(bk_row, width=48, height=30)
        self.auto_bk_hrs.insert(0, s.get("auto_backup_interval_hours", "24"))
        self.auto_bk_hrs.pack(side="left")
        ctk.CTkLabel(bk_row, text="hrs").pack(side="left", padx=(4, 8))
        ctk.CTkButton(bk_row, text="Save", width=65, height=30, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._save_bk_settings).pack(side="left")

        act_bar = ctk.CTkFrame(parent, fg_color="transparent")
        act_bar.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))
        ctk.CTkButton(act_bar, text="Create Manual Backup Now", height=36, fg_color=theme.PRIMARY, hover_color=theme.PRIMARY_HOVER, text_color="#FFFFFF", font=theme.font(13, "bold"), command=self._create_backup).pack(side="left", padx=4)
        ctk.CTkButton(act_bar, text="Verify Selected Backup", height=36, fg_color=theme.BLUE, text_color="#FFFFFF", command=self._verify_backup).pack(side="left", padx=4)
        ctk.CTkButton(act_bar, text="Safe Restore Selected", height=36, fg_color=theme.RED_SOFT, text_color=theme.RED, command=self._restore_backup).pack(side="left", padx=4)
        ctk.CTkButton(act_bar, text="Export MySQL Schema (.sql)", height=36, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self._export_ddl).pack(side="right", padx=4)

        self.bk_table = SortableTable(
            parent,
            columns=[("name", "Backup Filename", 280), ("size", "Size (KB)", 90), ("chk", "SHA-256 Verified", 120), ("date", "Created At", 160), ("path", "Path", 260)],
            empty_message="No backups created yet. Click 'Create Manual Backup Now'.",
        )
        self.bk_table.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))

    def _choose_bk_dir(self) -> None:
        d = filedialog.askdirectory(title="Select Backup Folder")
        if d:
            self.bk_dir_ent.delete(0, "end")
            self.bk_dir_ent.insert(0, d)
            self._save_bk_settings()

    def _save_bk_settings(self) -> None:
        update_settings(
            self.user_session,
            {
                "backup_folder": self.bk_dir_ent.get().strip(),
                "auto_backup_enabled": self.auto_bk_var.get(),
                "auto_backup_interval_hours": self.auto_bk_hrs.get().strip() or "24",
            },
        )
        self.toast.show("Backup settings saved.", "success")
        self.refresh()

    def _create_backup(self) -> None:
        try:
            p = create_backup(self.user_session, label="manual")
            self.toast.show(f"Backup created & checksummed: {p.name}", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _verify_backup(self) -> None:
        bpath = self.bk_table.get_selected_payload()
        if not bpath:
            self.toast.show("Select a backup row first.", "warning")
            return
        ok, msg = verify_backup_file(bpath)
        self.toast.show(msg, "success" if ok else "error")

    def _restore_backup(self) -> None:
        bpath = self.bk_table.get_selected_payload()
        if not bpath:
            bpath = filedialog.askopenfilename(title="Select Backup File to Restore", filetypes=[("Backup Files", "*.sql *.sqlite3")])
        if not bpath:
            return
        if not ask_confirm(
            self.winfo_toplevel(),
            "Confirm Safe Database Restore",
            f"Restore database from '{os.path.basename(bpath)}'?\n\nLibraryPro will automatically create a pre-restore safety backup of current data first.",
            confirm_text="Restore Database",
            danger=True,
        ):
            return
        try:
            safety = restore_backup(self.user_session, bpath)
            self.toast.show(f"Restored successfully! Pre-restore safety snapshot: {safety.name}", "success")
            self.refresh()
        except Exception as exc:
            self.toast.show(str(exc), "error")

    def _export_ddl(self) -> None:
        out = filedialog.asksaveasfilename(defaultextension=".sql", initialfile="librarypro_schema.sql", filetypes=[("SQL", "*.sql")])
        if not out:
            return
        export_mysql_ddl(out)
        self.toast.show(f"MySQL DDL exported to {os.path.basename(out)}.", "success")

    # =========================================================================
    # TAB 5: AUDIT & LOGIN LOGS
    # =========================================================================
    def _build_audit_tab(self, parent) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(parent, text="Audit Logs (Important Actions)", font=theme.font(13, "bold")).grid(row=0, column=0, sticky="w", padx=10, pady=6)
        ctk.CTkLabel(parent, text="Login Activity History", font=theme.font(13, "bold")).grid(row=0, column=1, sticky="w", padx=10, pady=6)

        self.audit_table = SortableTable(
            parent,
            columns=[("time", "Time", 125), ("user", "User", 90), ("act", "Action", 150), ("ent", "Entity", 100), ("det", "Details", 180)],
            empty_message="No audit entries.",
        )
        self.audit_table.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=(0, 8))

        self.login_table = SortableTable(
            parent,
            columns=[("time", "Time", 125), ("user", "Username", 100), ("ok", "Result", 85), ("host", "Machine", 110), ("reason", "Notes", 160)],
            empty_message="No login attempts logged.",
        )
        self.login_table.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=(0, 8))

    def refresh(self) -> None:
        self.ay_table.set_rows(
            [(a.id, [a.year_label, a.start_date.isoformat(), a.end_date.isoformat(), "Current" if a.is_current else "—"]) for a in list_academic_years()]
        )
        self.users_table.set_rows(
            [
                (
                    u.id,
                    [
                        u.username,
                        u.full_name,
                        u.role.name if u.role else "—",
                        u.email or "—",
                        u.last_login_at.strftime("%Y-%m-%d %H:%M") if u.last_login_at else "Never",
                        "Active" if u.is_active else "Inactive",
                    ],
                )
                for u in list_users()
            ]
        )
        self.bk_table.set_rows(
            [
                (b["path"], [b["name"], b["size_kb"], "Yes" if b["has_checksum"] else "No", b["modified"].strftime("%Y-%m-%d %H:%M"), b["path"]])
                for b in list_backups()
            ]
        )
        self.audit_table.set_rows(
            [(a.id, [a.created_at.strftime("%Y-%m-%d %H:%M"), a.username, a.action, f"{a.entity_type}:{a.entity_id or ''}", a.details_json or ""]) for a in list_audit_logs()]
        )
        self.login_table.set_rows(
            [(l.id, [l.logged_at.strftime("%Y-%m-%d %H:%M"), l.username_attempted, "Success" if l.success else "Failed", l.machine_name or "—", l.failure_reason or "OK"]) for l in list_login_activity()]
        )
        for t in (self.ay_table, self.users_table, self.bk_table, self.audit_table, self.login_table):
            t.apply_theme()


class AddUserDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, on_saved, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.on_saved = on_saved
        self.toast = toast
        self.title("Create Librarian Account")
        self.geometry("420x390")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        ctk.CTkLabel(self, text="Add Library Staff Account", font=theme.font(16, "bold")).pack(anchor="w", padx=22, pady=(16, 10))
        self.u_ent = ctk.CTkEntry(self, height=34, placeholder_text="Username *")
        self.u_ent.pack(fill="x", padx=22, pady=5)
        self.n_ent = ctk.CTkEntry(self, height=34, placeholder_text="Full Name *")
        self.n_ent.pack(fill="x", padx=22, pady=5)
        self.e_ent = ctk.CTkEntry(self, height=34, placeholder_text="Email (optional)")
        self.e_ent.pack(fill="x", padx=22, pady=5)

        roles = list_roles()
        self.role_map = {r.name: r.id for r in roles}
        self.role_var = ctk.StringVar(value="Librarian" if "Librarian" in self.role_map else next(iter(self.role_map.keys())))
        ctk.CTkOptionMenu(self, values=list(self.role_map.keys()), variable=self.role_var, height=34).pack(fill="x", padx=22, pady=5)

        self.p_ent = ctk.CTkEntry(self, height=34, placeholder_text="Password (8+ chars, letters + digits)", show="•")
        self.p_ent.pack(fill="x", padx=22, pady=5)

        self.err_lbl = ctk.CTkLabel(self, text="", font=theme.font(12), text_color=theme.RED, wraplength=370)
        self.err_lbl.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=12, side="bottom")
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Create User", width=120, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._save).pack(side="right")

    def _save(self):
        try:
            create_user(
                self.user_session,
                username=self.u_ent.get(),
                full_name=self.n_ent.get(),
                email=self.e_ent.get(),
                password=self.p_ent.get(),
                role_id=self.role_map[self.role_var.get()],
            )
            self.toast.show("Staff account created.", "success")
            self.on_saved()
            self.destroy()
        except Exception as exc:
            self.err_lbl.configure(text=str(exc))


class RolePermissionsDialog(ctk.CTkToplevel):
    def __init__(self, parent, *, user_session: UserSession, toast):
        super().__init__(parent)
        self.user_session = user_session
        self.toast = toast
        self.title("Configure Role Permissions")
        self.geometry("460x460")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        roles = list_roles()
        self.roles_map = {r.name: r for r in roles}
        self.role_var = ctk.StringVar(value="Librarian" if "Librarian" in self.roles_map else roles[0].name)

        ctk.CTkLabel(self, text="Role Permissions", font=theme.font(16, "bold")).pack(anchor="w", padx=20, pady=(14, 6))
        ctk.CTkOptionMenu(self, values=list(self.roles_map.keys()), variable=self.role_var, height=34, command=lambda _v: self._load_role()).pack(fill="x", padx=20, pady=6)

        self.perm_frame = ctk.CTkScrollableFrame(self, fg_color=theme.BG_SUBTLE, height=280)
        self.perm_frame.pack(fill="both", expand=True, padx=20, pady=8)

        self.perm_keys = [
            "dashboard", "books", "students", "courses", "circulation", "reservations",
            "fines", "reports", "email_center", "barcodes", "inventory", "ebooks",
            "waive_fines", "manage_users", "manage_settings", "manage_backups",
        ]
        self.vars: Dict[str, ctk.BooleanVar] = {}
        for k in self.perm_keys:
            v = ctk.BooleanVar(value=False)
            self.vars[k] = v
            ctk.CTkCheckBox(self.perm_frame, text=k.replace("_", " ").title(), variable=v).pack(anchor="w", padx=12, pady=3)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=12)
        ctk.CTkButton(btns, text="Close", width=90, fg_color=theme.BG_SUBTLE, text_color=theme.TEXT_PRIMARY, command=self.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(btns, text="Save Permissions", width=140, fg_color=theme.PRIMARY, text_color="#FFFFFF", command=self._save).pack(side="right")
        self._load_role()

    def _load_role(self):
        role = self.roles_map[self.role_var.get()]
        perms = json.loads(role.permissions_json or "{}")
        is_all = bool(perms.get("all"))
        for k, var in self.vars.items():
            var.set(is_all or bool(perms.get(k, False)))

    def _save(self):
        try:
            role = self.roles_map[self.role_var.get()]
            new_perms = {k: var.get() for k, var in self.vars.items()}
            if role.name == "Administrator":
                new_perms["all"] = True
            update_role_permissions(self.user_session, role.id, new_perms)
            self.toast.show(f"Updated permissions for {role.name}.", "success")
            self.destroy()
        except Exception as exc:
            self.toast.show(str(exc), "error")
