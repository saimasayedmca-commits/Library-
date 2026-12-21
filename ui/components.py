"""
Reusable CustomTkinter UI components: Cards, StatCards, Toast notifications,
Confirmation dialogs, PageHeader, and theme-aware SortableTable (Treeview).
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import customtkinter as ctk

from ui import theme


class Card(ctk.CTkFrame):
    """Elevated surface card with 1px subtle border and rounded corners."""

    def __init__(self, master, padding: int = 16, **kwargs):
        kwargs.setdefault("fg_color", theme.BG_SURFACE)
        kwargs.setdefault("border_color", theme.BORDER)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("corner_radius", 12)
        super().__init__(master, **kwargs)
        self._pad = padding


class PageHeader(ctk.CTkFrame):
    """Consistent module header with title, subtitle, and optional right-side action container."""

    def __init__(self, master, title: str, subtitle: str = "", **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.grid_columnconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            left, text=title, font=theme.font(22, "bold"), text_color=theme.TEXT_PRIMARY, anchor="w"
        ).pack(anchor="w")
        if subtitle:
            ctk.CTkLabel(
                left, text=subtitle, font=theme.font(12), text_color=theme.TEXT_SECONDARY, anchor="w"
            ).pack(anchor="w", pady=(2, 0))

        self.actions_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.actions_frame.grid(row=0, column=1, sticky="e")


class StatCard(Card):
    """Dashboard KPI card matching the reference design, clickable to jump to module."""

    def __init__(
        self,
        master,
        *,
        title: str,
        value: str,
        subtext: str = "",
        icon_text: str = "📚",
        accent_bg=theme.PRIMARY_SOFT,
        accent_fg=theme.PRIMARY_TEXT,
        on_click: Optional[Callable[[], None]] = None,
    ):
        super().__init__(master, corner_radius=12)
        self._on_click = on_click
        self.grid_columnconfigure(1, weight=1)

        icon_box = ctk.CTkFrame(self, fg_color=accent_bg, width=44, height=44, corner_radius=10)
        icon_box.grid(row=0, column=0, rowspan=3, padx=(14, 12), pady=14, sticky="n")
        icon_box.grid_propagate(False)
        icon_lbl = ctk.CTkLabel(icon_box, text=icon_text, font=theme.font(18, "bold"), text_color=accent_fg)
        icon_lbl.place(relx=0.5, rely=0.5, anchor="center")

        self._title_lbl = ctk.CTkLabel(
            self, text=title, font=theme.font(12, "bold"), text_color=theme.TEXT_SECONDARY, anchor="w"
        )
        self._title_lbl.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=(12, 0))

        self._val_lbl = ctk.CTkLabel(
            self, text=value, font=theme.font(22, "bold"), text_color=theme.TEXT_PRIMARY, anchor="w"
        )
        self._val_lbl.grid(row=1, column=1, sticky="ew", padx=(0, 14))

        self._sub_lbl = ctk.CTkLabel(
            self, text=subtext, font=theme.font(11), text_color=accent_fg, anchor="w"
        )
        self._sub_lbl.grid(row=2, column=1, sticky="ew", padx=(0, 14), pady=(0, 10))

        if on_click:
            self.configure(cursor="hand2")
            for w in (self, icon_box, icon_lbl, self._title_lbl, self._val_lbl, self._sub_lbl):
                w.bind("<Button-1>", lambda _e: on_click())

    def update_values(self, value: str, subtext: str = "") -> None:
        self._val_lbl.configure(text=value)
        if subtext is not None:
            self._sub_lbl.configure(text=subtext)


class ToastManager:
    """Floating bottom-right toast notifications."""

    def __init__(self, root_window: ctk.CTk):
        self.root = root_window
        self._current: Optional[ctk.CTkFrame] = None
        self._after_id: Optional[str] = None

    def show(self, message: str, kind: str = "info", duration_ms: int = 3800) -> None:
        if self._after_id:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self._current and self._current.winfo_exists():
            self._current.destroy()

        palette = {
            "success": (("#065F46", "#064E3B"), "#FFFFFF", "✓"),
            "error": (("#991B1B", "#7F1D1D"), "#FFFFFF", "✕"),
            "warning": (("#92400E", "#78350F"), "#FFFFFF", "⚠"),
            "info": (("#1E293B", "#0F172A"), "#FFFFFF", "ℹ"),
        }
        bg, fg, icon = palette.get(kind, palette["info"])

        toast = ctk.CTkFrame(self.root, fg_color=bg, corner_radius=10, border_width=1, border_color=theme.BORDER_STRONG)
        toast.place(relx=0.98, rely=0.96, anchor="se")

        inner = ctk.CTkFrame(toast, fg_color="transparent")
        inner.pack(padx=14, pady=10)
        ctk.CTkLabel(inner, text=f"{icon}  {message}", font=theme.font(13, "bold"), text_color=fg, wraplength=420, justify="left").pack(side="left")

        close_btn = ctk.CTkButton(
            inner, text="×", width=24, height=24, fg_color="transparent", hover_color="#334155", text_color=fg, command=toast.destroy
        )
        close_btn.pack(side="left", padx=(10, 0))

        self._current = toast
        self._after_id = self.root.after(duration_ms, lambda: toast.destroy() if toast.winfo_exists() else None)


class ConfirmDialog(ctk.CTkToplevel):
    """Modal confirmation dialog before destructive or critical actions."""

    def __init__(self, parent, title: str, message: str, confirm_text: str = "Confirm", danger: bool = False):
        super().__init__(parent)
        self.result = False
        self.title(title)
        self.geometry("440x200")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=theme.BG_SURFACE)

        # Center over parent
        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - 440) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - 200) // 2
        self.geometry(f"+{max(0, px)}+{max(0, py)}")

        ctk.CTkLabel(self, text=title, font=theme.font(16, "bold"), text_color=theme.TEXT_PRIMARY).pack(
            anchor="w", padx=20, pady=(18, 6)
        )
        ctk.CTkLabel(
            self, text=message, font=theme.font(13), text_color=theme.TEXT_SECONDARY, wraplength=400, justify="left"
        ).pack(anchor="w", padx=20, pady=(0, 16), fill="x")

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=(0, 16), side="bottom")
        ctk.CTkButton(
            btns,
            text="Cancel",
            width=100,
            fg_color=theme.BG_SUBTLE,
            text_color=theme.TEXT_PRIMARY,
            hover_color=theme.BORDER,
            command=self._cancel,
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            btns,
            text=confirm_text,
            width=120,
            fg_color=theme.RED if danger else theme.PRIMARY,
            hover_color="#B91C1C" if danger else theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            command=self._confirm,
        ).pack(side="right")

        self.bind("<Escape>", lambda _e: self._cancel())
        self.wait_window()

    def _confirm(self):
        self.result = True
        self.destroy()

    def _cancel(self):
        self.result = False
        self.destroy()


def ask_confirm(parent, title: str, message: str, confirm_text: str = "Confirm", danger: bool = False) -> bool:
    return ConfirmDialog(parent, title, message, confirm_text=confirm_text, danger=danger).result


class SortableTable(ctk.CTkFrame):
    """
    Theme-aware, sortable, scrollable data table built on ttk.Treeview with empty state.
    Stores optional row_id / metadata per row for clean selection handling.
    """

    _style_counter = 0

    def __init__(
        self,
        master,
        columns: Sequence[Tuple[str, str, int]],  # [(col_key, heading, width_px), ...]
        *,
        on_select: Optional[Callable[[Optional[Any]], None]] = None,
        on_double_click: Optional[Callable[[Any], None]] = None,
        empty_message: str = "No records found.",
        height: int = 12,
    ):
        super().__init__(master, fg_color=theme.BG_SURFACE, border_color=theme.BORDER, border_width=1, corner_radius=10)
        SortableTable._style_counter += 1
        self._style_name = f"LPTable{SortableTable._style_counter}.Treeview"
        self._columns = list(columns)
        self._on_select = on_select
        self._on_double_click = on_double_click
        self._row_payloads: Dict[str, Any] = {}
        self._sort_reverse: Dict[str, bool] = {}

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        col_keys = [c[0] for c in self._columns]
        self.tree = ttk.Treeview(self, columns=col_keys, show="headings", selectmode="browse", height=height, style=self._style_name)

        for key, heading, width in self._columns:
            self.tree.heading(key, text=heading, command=lambda k=key: self._sort_by(k))
            self.tree.column(key, width=width, minwidth=max(50, width // 2), anchor="w")

        vsb = ctk.CTkScrollbar(self, orientation="vertical", command=self.tree.yview)
        hsb = ctk.CTkScrollbar(self, orientation="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew", padx=(4, 0), pady=(4, 0))
        vsb.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=4)
        hsb.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 4))

        self._empty_lbl = ctk.CTkLabel(
            self, text=empty_message, font=theme.font(13), text_color=theme.TEXT_MUTED
        )

        self.tree.bind("<<TreeviewSelect>>", self._handle_select)
        self.tree.bind("<Double-1>", self._handle_double_click)
        self.apply_theme()

    def apply_theme(self) -> None:
        is_dark = ctk.get_appearance_mode().lower() == "dark"
        bg = "#162032" if is_dark else "#FFFFFF"
        alt_bg = "#1E293B" if is_dark else "#F8FAFC"
        fg = "#F8FAFC" if is_dark else "#0F172A"
        hdr_bg = "#1E293B" if is_dark else "#F1F5F9"
        hdr_fg = "#CBD5E1" if is_dark else "#334155"
        sel_bg = "#065F46" if is_dark else "#D1FAE5"
        sel_fg = "#FFFFFF" if is_dark else "#065F46"

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            self._style_name,
            background=bg,
            foreground=fg,
            fieldbackground=bg,
            rowheight=32,
            borderwidth=0,
            font=(theme.FONT_FAMILY, 10),
        )
        style.configure(
            f"{self._style_name}.Heading",
            background=hdr_bg,
            foreground=hdr_fg,
            relief="flat",
            borderwidth=0,
            font=(theme.FONT_FAMILY, 10, "bold"),
            padding=(8, 6),
        )
        style.map(
            self._style_name,
            background=[("selected", sel_bg)],
            foreground=[("selected", sel_fg)],
        )
        style.map(f"{self._style_name}.Heading", background=[("active", hdr_bg)])
        self.tree.tag_configure("odd", background=alt_bg)
        self.tree.tag_configure("even", background=bg)

    def set_rows(self, rows: List[Tuple[Any, Sequence[Any]]]) -> None:
        """Populate rows where each item is (payload_obj_or_id, [col_values...])."""
        self.tree.delete(*self.tree.get_children())
        self._row_payloads.clear()
        if not rows:
            self._empty_lbl.place(relx=0.5, rely=0.5, anchor="center")
            return
        self._empty_lbl.place_forget()

        for idx, (payload, values) in enumerate(rows):
            tag = "odd" if idx % 2 else "even"
            iid = self.tree.insert("", "end", values=[str(v) if v is not None else "—" for v in values], tags=(tag,))
            self._row_payloads[iid] = payload

    def get_selected_payload(self) -> Optional[Any]:
        sel = self.tree.selection()
        if not sel:
            return None
        return self._row_payloads.get(sel[0])

    def _handle_select(self, _event) -> None:
        if self._on_select:
            self._on_select(self.get_selected_payload())

    def _handle_double_click(self, _event) -> None:
        payload = self.get_selected_payload()
        if payload is not None and self._on_double_click:
            self._on_double_click(payload)

    def _sort_by(self, col_key: str) -> None:
        rev = self._sort_reverse.get(col_key, False)
        items = [(self.tree.set(k, col_key), k) for k in self.tree.get_children("")]

        def _sort_key(pair):
            val = pair[0].replace(",", "").replace("₹", "").replace("$", "").strip()
            try:
                return (0, float(val))
            except ValueError:
                return (1, val.lower())

        items.sort(key=_sort_key, reverse=rev)
        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)
            self.tree.item(k, tags=("odd" if index % 2 else "even",))
        self._sort_reverse[col_key] = not rev
