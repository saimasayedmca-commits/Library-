"""
Executive Dashboard View matching the reference layout with real database queries,
interactive Matplotlib charts, and the 8 mandatory Quick Actions.
"""
from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from services.report_service import get_dashboard_metrics
from services.settings_service import get_setting
from ui import theme
from ui.components import Card, StatCard
from utils.helpers import format_currency, format_date


class DashboardView(ctk.CTkScrollableFrame):
    def __init__(
        self,
        master,
        *,
        on_navigate: Callable[[str, Optional[dict]], None],
        academic_year_id: Optional[int] = None,
    ):
        super().__init__(master, fg_color="transparent")
        self._on_navigate = on_navigate
        self._academic_year_id = academic_year_id
        self._chart_canvases = []

        self.grid_columnconfigure(0, weight=1)
        self._build_and_populate()

    def set_academic_year(self, ay_id: Optional[int]) -> None:
        self._academic_year_id = ay_id
        self.refresh()

    def refresh(self) -> None:
        for c in self._chart_canvases:
            try:
                c.get_tk_widget().destroy()
            except Exception:
                pass
        self._chart_canvases.clear()
        for w in self.winfo_children():
            w.destroy()
        self._build_and_populate()

    def _build_and_populate(self) -> None:
        data = get_dashboard_metrics(self._academic_year_id)
        curr = get_setting("currency_symbol", "₹")
        is_dark = ctk.get_appearance_mode().lower() == "dark"

        # 1. Top 6 KPI Stat Cards
        kpi_row = ctk.CTkFrame(self, fg_color="transparent")
        kpi_row.pack(fill="x", pady=(0, 14))
        for i in range(6):
            kpi_row.grid_columnconfigure(i, weight=1, uniform="kpi")

        StatCard(
            kpi_row,
            title="Total Books",
            value=f"{data['total_books']:,}",
            subtext=f"{data['total_titles']:,} unique titles",
            icon_text="📚",
            accent_bg=theme.PRIMARY_SOFT,
            accent_fg=theme.PRIMARY_TEXT,
            on_click=lambda: self._on_navigate("catalog", None),
        ).grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        StatCard(
            kpi_row,
            title="Total Members",
            value=f"{data['total_members']:,}",
            subtext="Active library members",
            icon_text="👥",
            accent_bg=theme.BLUE_SOFT,
            accent_fg=theme.BLUE,
            on_click=lambda: self._on_navigate("students", None),
        ).grid(row=0, column=1, sticky="nsew", padx=4)

        StatCard(
            kpi_row,
            title="Books Issued",
            value=f"{data['books_issued']:,}",
            subtext=f"{data['total_issues_period']:,} total tx",
            icon_text="🔄",
            accent_bg=theme.PURPLE_SOFT,
            accent_fg=theme.PURPLE,
            on_click=lambda: self._on_navigate("issue_history", None),
        ).grid(row=0, column=2, sticky="nsew", padx=4)

        StatCard(
            kpi_row,
            title="Books Returned",
            value=f"{data['books_returned']:,}",
            subtext="Completed returns",
            icon_text="↩",
            accent_bg=theme.AMBER_SOFT,
            accent_fg=theme.AMBER,
            on_click=lambda: self._on_navigate("return_history", None),
        ).grid(row=0, column=3, sticky="nsew", padx=4)

        StatCard(
            kpi_row,
            title="Overdue Books",
            value=f"{data['overdue_books']:,}",
            subtext="Requires follow-up",
            icon_text="⏰",
            accent_bg=theme.RED_SOFT,
            accent_fg=theme.RED,
            on_click=lambda: self._on_navigate("overdue_books", None),
        ).grid(row=0, column=4, sticky="nsew", padx=4)

        if data["ebooks_enabled"]:
            StatCard(
                kpi_row,
                title="E-Books",
                value=f"{data['ebooks_count']:,}",
                subtext=f"{data['ebooks_accesses']:,} accesses",
                icon_text="📱",
                accent_bg=theme.TEAL_SOFT,
                accent_fg=theme.TEAL,
                on_click=lambda: self._on_navigate("ebooks", None),
            ).grid(row=0, column=5, sticky="nsew", padx=(8, 0))
        else:
            StatCard(
                kpi_row,
                title="Fine Collected",
                value=format_currency(data["fine_summary"]["collected"], curr),
                subtext=f"Due: {format_currency(data['fine_summary']['unpaid'], curr)}",
                icon_text="💳",
                accent_bg=theme.TEAL_SOFT,
                accent_fg=theme.TEAL,
                on_click=lambda: self._on_navigate("fines", None),
            ).grid(row=0, column=5, sticky="nsew", padx=(8, 0))

        # 2. Middle Row: Circulation Overview | Books by Category | Recent Activities
        mid_row = ctk.CTkFrame(self, fg_color="transparent")
        mid_row.pack(fill="x", pady=(0, 14))
        mid_row.grid_columnconfigure(0, weight=5, uniform="mid")
        mid_row.grid_columnconfigure(1, weight=4, uniform="mid")
        mid_row.grid_columnconfigure(2, weight=4, uniform="mid")

        # 2A. Circulation Overview Chart
        circ_card = Card(mid_row)
        circ_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._card_header(circ_card, "Circulation Overview", "Monthly Issued vs Returned", lambda: self._on_navigate("reports", None), "Reports")
        self._render_circulation_chart(circ_card, data["circulation_chart"], is_dark)

        # 2B. Books by Category Donut
        cat_card = Card(mid_row)
        cat_card.grid(row=0, column=1, sticky="nsew", padx=4)
        self._card_header(cat_card, "Books by Category", f"{data['total_books']:,} physical copies", lambda: self._on_navigate("catalog", None), "Catalog")
        self._render_category_chart(cat_card, data["books_by_category"], data["total_books"], is_dark)

        # 2C. Recent Activities
        act_card = Card(mid_row)
        act_card.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        self._card_header(act_card, "Recent Activities", "Live audit trail", lambda: self._on_navigate("settings", {"tab": "audit"}), "View all")
        act_body = ctk.CTkFrame(act_card, fg_color="transparent")
        act_body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        if not data["recent_activities"]:
            ctk.CTkLabel(act_body, text="No recorded activities yet.", font=theme.font(12), text_color=theme.TEXT_MUTED).pack(pady=30)
        else:
            for log in data["recent_activities"]:
                row = ctk.CTkFrame(act_body, fg_color=theme.BG_SUBTLE, corner_radius=8)
                row.pack(fill="x", pady=3)
                ctk.CTkLabel(
                    row,
                    text=log.action.replace("_", " ").title(),
                    font=theme.font(11, "bold"),
                    text_color=theme.TEXT_PRIMARY,
                ).pack(side="left", padx=10, pady=6)
                ctk.CTkLabel(
                    row,
                    text=f"{log.username} • {log.created_at.strftime('%d %b %H:%M')}",
                    font=theme.font(10),
                    text_color=theme.TEXT_SECONDARY,
                ).pack(side="right", padx=10, pady=6)

        # 3. Second Row: Overdue Books | New Members | Course Usage & Fine Summary
        row2 = ctk.CTkFrame(self, fg_color="transparent")
        row2.pack(fill="x", pady=(0, 14))
        row2.grid_columnconfigure(0, weight=5, uniform="r2")
        row2.grid_columnconfigure(1, weight=4, uniform="r2")
        row2.grid_columnconfigure(2, weight=4, uniform="r2")

        # 3A. Overdue Books
        ov_card = Card(row2)
        ov_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._card_header(ov_card, "Overdue Books", "Books past due date", lambda: self._on_navigate("overdue_books", None), "View all")
        ov_body = ctk.CTkFrame(ov_card, fg_color="transparent")
        ov_body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        if not data["overdue_items"]:
            ctk.CTkLabel(ov_body, text="No overdue books right now.", font=theme.font(12), text_color=theme.PRIMARY_TEXT).pack(pady=24)
        else:
            for item in data["overdue_items"]:
                r = ctk.CTkFrame(ov_body, fg_color=theme.BG_SUBTLE, corner_radius=8)
                r.pack(fill="x", pady=3)
                left = ctk.CTkFrame(r, fg_color="transparent")
                left.pack(side="left", fill="x", expand=True, padx=10, pady=6)
                ctk.CTkLabel(left, text=item["title"][:32], font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY, anchor="w").pack(anchor="w")
                ctk.CTkLabel(left, text=f"{item['member']} ({item['course']}) • Due {item['due_date']}", font=theme.font(10), text_color=theme.TEXT_SECONDARY, anchor="w").pack(anchor="w")
                ctk.CTkLabel(
                    r,
                    text=f"{item['days_overdue']}d",
                    font=theme.font(11, "bold"),
                    fg_color=theme.RED_SOFT,
                    text_color=theme.RED,
                    corner_radius=6,
                    width=42,
                ).pack(side="right", padx=10, pady=6)

        # 3B. New Members
        mem_card = Card(row2)
        mem_card.grid(row=0, column=1, sticky="nsew", padx=4)
        self._card_header(mem_card, "New Members", "Recently registered students", lambda: self._on_navigate("students", None), "View all")
        mem_body = ctk.CTkFrame(mem_card, fg_color="transparent")
        mem_body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        if not data["new_members"]:
            ctk.CTkLabel(mem_body, text="No members registered yet.", font=theme.font(12), text_color=theme.TEXT_MUTED).pack(pady=24)
        else:
            for stu in data["new_members"]:
                r = ctk.CTkFrame(mem_body, fg_color=theme.BG_SUBTLE, corner_radius=8)
                r.pack(fill="x", pady=3)
                ctk.CTkLabel(r, text=stu.full_name[:24], font=theme.font(12, "bold"), text_color=theme.TEXT_PRIMARY).pack(side="left", padx=10, pady=6)
                course_txt = stu.course.code if stu.course else "—"
                ctk.CTkLabel(r, text=f"{course_txt} • {stu.joined_on.strftime('%d %b')}", font=theme.font(11), text_color=theme.TEXT_SECONDARY).pack(side="right", padx=10, pady=6)

        # 3C. Fine Collection & Course Usage Summary
        fine_card = Card(row2)
        fine_card.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        self._card_header(fine_card, "Fine & Course Summary", "Real-time collections & course activity", lambda: self._on_navigate("fines", None), "Fines")
        f_body = ctk.CTkFrame(fine_card, fg_color="transparent")
        f_body.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        fs = data["fine_summary"]
        kpi_f = ctk.CTkFrame(f_body, fg_color=theme.BG_SUBTLE, corner_radius=8)
        kpi_f.pack(fill="x", pady=(0, 8))
        for col_i in range(3):
            kpi_f.grid_columnconfigure(col_i, weight=1)
        for idx, (lbl, val, clr) in enumerate(
            [
                ("Assessed", format_currency(fs["assessed"], curr), theme.TEXT_PRIMARY),
                ("Collected", format_currency(fs["collected"], curr), theme.PRIMARY_TEXT),
                ("Unpaid", format_currency(fs["unpaid"], curr), theme.RED),
            ]
        ):
            box = ctk.CTkFrame(kpi_f, fg_color="transparent")
            box.grid(row=0, column=idx, pady=8, padx=6)
            ctk.CTkLabel(box, text=lbl, font=theme.font(10), text_color=theme.TEXT_SECONDARY).pack()
            ctk.CTkLabel(box, text=val, font=theme.font(13, "bold"), text_color=clr).pack()

        max_c = max([c["count"] for c in data["course_usage"]] or [1]) or 1
        for cu in data["course_usage"]:
            line = ctk.CTkFrame(f_body, fg_color="transparent")
            line.pack(fill="x", pady=2)
            ctk.CTkLabel(line, text=cu["code"], width=62, anchor="w", font=theme.font(11, "bold"), text_color=theme.TEXT_PRIMARY).pack(side="left")
            bar = ctk.CTkProgressBar(line, height=8, progress_color=theme.PRIMARY, fg_color=theme.BORDER)
            bar.set(cu["count"] / max_c if max_c else 0)
            bar.pack(side="left", fill="x", expand=True, padx=8)
            ctk.CTkLabel(line, text=str(cu["count"]), width=34, anchor="e", font=theme.font(11), text_color=theme.TEXT_SECONDARY).pack(side="right")

        # 4. Bottom Row: Recently Issued Books | 8 Mandatory Quick Actions
        bot_row = ctk.CTkFrame(self, fg_color="transparent")
        bot_row.pack(fill="x", pady=(0, 10))
        bot_row.grid_columnconfigure(0, weight=7, uniform="bot")
        bot_row.grid_columnconfigure(1, weight=5, uniform="bot")

        rec_card = Card(bot_row)
        rec_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._card_header(rec_card, "Recently Issued Books", "Latest circulation desk transactions", lambda: self._on_navigate("issue_history", None), "View all")
        rec_body = ctk.CTkFrame(rec_card, fg_color="transparent")
        rec_body.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        if not data["recent_issues"]:
            ctk.CTkLabel(rec_body, text="No books issued yet. Use Quick Actions -> Issue Book to begin.", font=theme.font(12), text_color=theme.TEXT_MUTED).pack(pady=30)
        else:
            hdr_r = ctk.CTkFrame(rec_body, fg_color=theme.BG_SUBTLE, corner_radius=6)
            hdr_r.pack(fill="x", pady=(0, 4))
            for col_i, (h_txt, w) in enumerate([("Book Title", 180), ("Member", 130), ("Issued On", 90), ("Due On", 90), ("Barcode", 100)]):
                ctk.CTkLabel(hdr_r, text=h_txt, width=w, anchor="w", font=theme.font(11, "bold"), text_color=theme.TEXT_SECONDARY).pack(side="left", padx=6, pady=6)
            for tx in data["recent_issues"]:
                row_f = ctk.CTkFrame(rec_body, fg_color="transparent")
                row_f.pack(fill="x", pady=2)
                vals = [
                    (tx.book_copy.book_title.title[:26], 180),
                    (tx.student.full_name[:18], 130),
                    (tx.issue_date.strftime("%d %b %Y"), 90),
                    (tx.due_date.strftime("%d %b %Y"), 90),
                    (tx.book_copy.barcode, 100),
                ]
                for v, w in vals:
                    ctk.CTkLabel(row_f, text=v, width=w, anchor="w", font=theme.font(11), text_color=theme.TEXT_PRIMARY).pack(side="left", padx=6, pady=4)

        # Quick Actions (All 8 Mandatory Actions)
        qa_card = Card(bot_row)
        qa_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self._card_header(qa_card, "Quick Actions", "Instant access to daily library operations", None, "")
        qa_grid = ctk.CTkFrame(qa_card, fg_color="transparent")
        qa_grid.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        for c in range(4):
            qa_grid.grid_columnconfigure(c, weight=1, uniform="qa")
        for r in range(2):
            qa_grid.grid_rowconfigure(r, weight=1, uniform="qar")

        quick_actions = [
            ("Add New Book", "📖", theme.PRIMARY_SOFT, theme.PRIMARY_TEXT, lambda: self._on_navigate("catalog", {"open_add": True})),
            ("Issue Book", "📤", theme.BLUE_SOFT, theme.BLUE, lambda: self._on_navigate("issue_book", None)),
            ("Add Member", "👤", theme.PURPLE_SOFT, theme.PURPLE, lambda: self._on_navigate("students", {"open_add": True})),
            ("Return Book", "📥", theme.AMBER_SOFT, theme.AMBER, lambda: self._on_navigate("return_book", None)),
            ("Reserve Book", "🔖", theme.RED_SOFT, theme.RED, lambda: self._on_navigate("reservations", {"open_add": True})),
            ("Send Email", "✉", theme.TEAL_SOFT, theme.TEAL, lambda: self._on_navigate("email_center", None)),
            ("Generate Report", "📊", theme.INDIGO_SOFT, theme.INDIGO, lambda: self._on_navigate("reports", None)),
            ("Barcode Print", "🏷", theme.PRIMARY_SOFT, theme.PRIMARY_TEXT, lambda: self._on_navigate("barcodes", None)),
        ]
        for idx, (label, icon, bg_c, fg_c, cmd) in enumerate(quick_actions):
            r_idx, c_idx = divmod(idx, 4)
            btn_frame = ctk.CTkFrame(qa_grid, fg_color=theme.BG_SUBTLE, corner_radius=10, border_width=1, border_color=theme.BORDER, cursor="hand2")
            btn_frame.grid(row=r_idx, column=c_idx, sticky="nsew", padx=4, pady=4)
            icon_pill = ctk.CTkFrame(btn_frame, fg_color=bg_c, width=36, height=36, corner_radius=8)
            icon_pill.pack(pady=(10, 4))
            icon_pill.pack_propagate(False)
            il = ctk.CTkLabel(icon_pill, text=icon, font=theme.font(16), text_color=fg_c)
            il.place(relx=0.5, rely=0.5, anchor="center")
            tl = ctk.CTkLabel(btn_frame, text=label, font=theme.font(11, "bold"), text_color=theme.TEXT_PRIMARY)
            tl.pack(pady=(0, 8), padx=4)
            for w in (btn_frame, icon_pill, il, tl):
                w.bind("<Button-1>", lambda _e, f=cmd: f())

    def _card_header(self, parent: Card, title: str, subtitle: str, action_cb: Optional[Callable[[], None]], action_lbl: str) -> None:
        hdr = ctk.CTkFrame(parent, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(12, 8))
        left = ctk.CTkFrame(hdr, fg_color="transparent")
        left.pack(side="left")
        ctk.CTkLabel(left, text=title, font=theme.font(14, "bold"), text_color=theme.TEXT_PRIMARY).pack(anchor="w")
        if subtitle:
            ctk.CTkLabel(left, text=subtitle, font=theme.font(11), text_color=theme.TEXT_SECONDARY).pack(anchor="w")
        if action_cb and action_lbl:
            ctk.CTkButton(
                hdr,
                text=action_lbl,
                height=26,
                width=70,
                fg_color="transparent",
                hover_color=theme.BG_SUBTLE,
                text_color=theme.PRIMARY_TEXT,
                font=theme.font(11, "bold"),
                command=action_cb,
            ).pack(side="right")

    def _render_circulation_chart(self, parent: Card, chart_data: dict, is_dark: bool) -> None:
        bg = "#162032" if is_dark else "#FFFFFF"
        fg = "#CBD5E1" if is_dark else "#475569"
        grid_c = "#2A3950" if is_dark else "#E2E8F0"

        fig = Figure(figsize=(4.4, 2.3), dpi=96, facecolor=bg)
        ax = fig.add_subplot(111, facecolor=bg)
        labels = chart_data["labels"]
        issued = chart_data["issued"]
        returned = chart_data["returned"]

        ax.plot(labels, issued, color="#10B981", marker="o", markersize=4, linewidth=2, label="Issued")
        ax.plot(labels, returned, color="#3B82F6", marker="o", markersize=4, linewidth=2, label="Returned")
        ax.fill_between(range(len(labels)), issued, color="#10B981", alpha=0.08)
        ax.grid(axis="y", linestyle="--", linewidth=0.6, color=grid_c)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(grid_c)
        ax.spines["bottom"].set_color(grid_c)
        ax.tick_params(colors=fg, labelsize=8)
        ax.legend(frameon=False, loc="upper left", fontsize=8, labelcolor=fg)
        fig.tight_layout(pad=1.0)

        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._chart_canvases.append(canvas)

    def _render_category_chart(self, parent: Card, categories: list, total_books: int, is_dark: bool) -> None:
        non_zero = [c for c in categories if c["count"] > 0]
        if not non_zero or total_books == 0:
            ctk.CTkLabel(
                parent,
                text="Add books to visualize category distribution.",
                font=theme.font(12),
                text_color=theme.TEXT_MUTED,
            ).pack(expand=True, pady=50)
            return

        bg = "#162032" if is_dark else "#FFFFFF"
        fg = "#F8FAFC" if is_dark else "#0F172A"
        fig = Figure(figsize=(3.8, 2.3), dpi=96, facecolor=bg)
        ax = fig.add_subplot(111, facecolor=bg)
        counts = [c["count"] for c in non_zero[:6]]
        colors_list = [c["color"] or "#10B981" for c in non_zero[:6]]
        wedges, _ = ax.pie(counts, colors=colors_list, startangle=90, wedgeprops={"width": 0.38, "edgecolor": bg})
        ax.text(0, 0, f"{total_books:,}\nCopies", ha="center", va="center", fontsize=9, fontweight="bold", color=fg)
        ax.axis("equal")

        legend_labels = [f"{c['name'][:16]} ({c['count']})" for c in non_zero[:6]]
        ax.legend(wedges, legend_labels, loc="center left", bbox_to_anchor=(0.9, 0.5), frameon=False, fontsize=7.5, labelcolor=fg)
        fig.tight_layout(pad=0.6)

        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=6, pady=(0, 10))
        self._chart_canvases.append(canvas)
