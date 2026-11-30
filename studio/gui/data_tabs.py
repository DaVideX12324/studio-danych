"""Zakładki tylko do odczytu: podgląd danych i profil."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from ..profiling import profile_frame
from .display import (CURRENT, PREVIEW_ROWS, chosen_frame, format_count, preview_table, profile_summary,
                      profile_table, stats_table, tokens_summary)
from .widgets import Table, data_choice_buttons

if TYPE_CHECKING:
    from .app import StudioApp


class PreviewTab:
    title = "Podgląd danych"

    def __init__(self, parent: tk.Misc, app: StudioApp) -> None:
        self.app = app
        self.frame = ttk.Frame(parent, padding=8)
        self.which = tk.StringVar(master=self.frame, value=CURRENT)

        top = ttk.Frame(self.frame)
        top.pack(fill="x")
        data_choice_buttons(top, self.which, self.refresh)
        self.info = ttk.Label(top)
        self.info.pack(side="left")

        self.table = Table(self.frame, height=20)
        self.table.frame.pack(fill="both", expand=True, pady=(8, 0))

    def refresh(self) -> None:
        session = self.app.session
        if session is None:
            self.table.show([], [])
            self.info["text"] = "Wczytaj plik CSV."
            return

        frame = chosen_frame(session, self.which.get())
        headings, rows = preview_table(frame, PREVIEW_ROWS)
        self.table.show(headings, rows)
        self.info["text"] = f"Pierwsze {len(rows)} z {format_count(len(frame))} rekordów."


class ProfileTab:
    title = "Profil"

    def __init__(self, parent: tk.Misc, app: StudioApp) -> None:
        self.app = app
        self.frame = ttk.Frame(parent, padding=8)
        self.which = tk.StringVar(master=self.frame, value=CURRENT)

        top = ttk.Frame(self.frame)
        top.pack(fill="x")
        data_choice_buttons(top, self.which, self.refresh)

        self.summary = ttk.Label(self.frame, style="Bold.TLabel")
        self.summary.pack(fill="x", pady=(8, 0))
        self.tokens = ttk.Label(self.frame, wraplength=1100, justify="left")
        self.tokens.pack(fill="x", pady=(2, 8))

        ttk.Label(self.frame, text="Kolumny: typ, braki i liczba unikalnych wartości").pack(anchor="w")
        self.columns_table = Table(self.frame, height=8)
        self.columns_table.frame.pack(fill="both", expand=True)

        ttk.Label(self.frame, text="Statystyki opisowe kolumn liczbowych").pack(anchor="w", pady=(8, 0))
        self.stats_table = Table(self.frame, height=8)
        self.stats_table.frame.pack(fill="both", expand=True)

    def refresh(self) -> None:
        session = self.app.session
        if session is None:
            self.summary["text"] = "Wczytaj plik CSV, aby zobaczyć profil danych."
            self.tokens["text"] = ""
            self.columns_table.show([], [])
            self.stats_table.show([], [])
            return

        frame = chosen_frame(session, self.which.get())
        profile = profile_frame(frame)
        self.summary["text"] = profile_summary(profile)
        self.tokens["text"] = tokens_summary(frame)
        self.columns_table.show(*profile_table(profile))
        self.stats_table.show(*stats_table(profile))
