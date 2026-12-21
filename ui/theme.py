"""
Design system tokens, colors, and typography for LibraryPro (Light & Dark themes).
Inspired by modern enterprise SaaS dashboards and the reference layout.
"""
from __future__ import annotations

import customtkinter as ctk

# Color tuples: (Light Mode, Dark Mode)
BG_APP = ("#F5F7FA", "#0B1120")
BG_SURFACE = ("#FFFFFF", "#162032")
BG_SIDEBAR = ("#FFFFFF", "#111827")
BG_SUBTLE = ("#F8FAFC", "#1E293B")
BG_INPUT = ("#F8FAFC", "#1E293B")

BORDER = ("#E2E8F0", "#2A3950")
BORDER_STRONG = ("#CBD5E1", "#3B4D6B")

TEXT_PRIMARY = ("#0F172A", "#F8FAFC")
TEXT_SECONDARY = ("#64748B", "#94A3B8")
TEXT_MUTED = ("#94A3B8", "#64748B")

PRIMARY = ("#10B981", "#10B981")
PRIMARY_HOVER = ("#059669", "#059669")
PRIMARY_SOFT = ("#E8F8F0", "#064E3B")
PRIMARY_TEXT = ("#059669", "#34D399")

BLUE = ("#2563EB", "#3B82F6")
BLUE_SOFT = ("#EFF6FF", "#1E3A8A")
PURPLE = ("#7C3AED", "#8B5CF6")
PURPLE_SOFT = ("#F5F3FF", "#4C1D95")
AMBER = ("#D97706", "#F59E0B")
AMBER_SOFT = ("#FFFBEB", "#78350F")
RED = ("#DC2626", "#EF4444")
RED_SOFT = ("#FEF2F2", "#7F1D1D")
TEAL = ("#0D9488", "#14B8A6")
TEAL_SOFT = ("#F0FDFA", "#134E4A")
INDIGO = ("#4F46E5", "#6366F1")
INDIGO_SOFT = ("#EEF2FF", "#312E81")

FONT_FAMILY = "Segoe UI"


def font(size: int = 13, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family=FONT_FAMILY, size=size, weight=weight)
