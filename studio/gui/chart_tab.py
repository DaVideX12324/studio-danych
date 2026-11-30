"""Zakładka wykresu: wybór rodzaju i kolumn z list dopasowanych do typów danych.

Listy kolumn są budowane od nowa przy każdej zmianie danych i rodzaju wykresu.
Przycisk "Sprawdź wykres" buduje Figure z tych samych funkcji co raport z lab 7, więc niepoprawny
wybór (np. kolumna stała albo tekstowa) jest blokowany z komunikatem z walidacji (ChartError).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

import pandas as pd
from matplotlib.figure import Figure

from ..charts import CHART_KINDS, ChartSpec, build_comparison_figure, build_figure
from ..session import DataSession
from .forms import (CHART_FIELDS, CHART_HINTS, METHOD_LABELS, chart_column_choices, chart_spec_from_form,
                    key_for_label, kind_labels)
from .widgets import form_row, set_choices

if TYPE_CHECKING:
    from .app import StudioApp


def set_enabled(widget: tk.Widget, enabled: bool) -> None:
    """Pole wyboru bez wpisywania ma stan 'readonly', pozostałe 'normal'."""
    if not enabled:
        widget.configure(state="disabled")
    elif isinstance(widget, ttk.Combobox):
        widget.configure(state="readonly")
    else:
        widget.configure(state="normal")


class ChartTab:
    title = "Wykres"

    def __init__(self, parent: tk.Misc, app: StudioApp) -> None:
        self.app = app
        self.frame = ttk.Frame(parent, padding=8)

        self.kind = tk.StringVar(master=self.frame, value=CHART_KINDS["histogram"])
        self.x = tk.StringVar(master=self.frame)
        self.y = tk.StringVar(master=self.frame)
        self.by = tk.StringVar(master=self.frame)
        self.bins = tk.StringVar(master=self.frame)
        self.log_scale = tk.BooleanVar(master=self.frame, value=False)
        self.method = tk.StringVar(master=self.frame, value=METHOD_LABELS["pearson"])
        self.chart_title = tk.StringVar(master=self.frame)
        self.compare = tk.BooleanVar(master=self.frame, value=False)
        self.show_all = tk.BooleanVar(master=self.frame, value=False)

        self.build_form()

        self.preview = ttk.LabelFrame(self.frame, text="Wykres", padding=8)
        self.preview.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.result = ttk.Label(self.preview, wraplength=650, justify="left")
        self.result.pack(anchor="nw")

    def build_form(self) -> None:
        form = ttk.LabelFrame(self.frame, text="Parametry wykresu", padding=8)
        form.pack(side="left", fill="y")
        form.columnconfigure(1, weight=1)

        kind_box = ttk.Combobox(form, textvariable=self.kind, values=kind_labels(), state="readonly")
        kind_box.bind("<<ComboboxSelected>>", self.update_fields)
        self.x_box = ttk.Combobox(form, textvariable=self.x, state="readonly", width=28)
        self.y_box = ttk.Combobox(form, textvariable=self.y, state="readonly", width=28)
        self.by_box = ttk.Combobox(form, textvariable=self.by, state="readonly", width=28)
        self.bins_entry = ttk.Entry(form, textvariable=self.bins)
        self.log_check = ttk.Checkbutton(form, text="skala logarytmiczna", variable=self.log_scale)
        self.method_box = ttk.Combobox(form, textvariable=self.method, values=list(METHOD_LABELS.values()),
                                       state="readonly")

        form_row(form, 0, "Rodzaj wykresu:", kind_box)
        form_row(form, 1, "Kolumna X:", self.x_box)
        form_row(form, 2, "Kolumna Y:", self.y_box)
        form_row(form, 3, "Grupy:", self.by_box)
        form_row(form, 4, "Przedziały (bins):", self.bins_entry)
        form_row(form, 5, "", self.log_check)
        form_row(form, 6, "Metoda korelacji:", self.method_box)
        form_row(form, 7, "Tytuł (puste = domyślny):", ttk.Entry(form, textvariable=self.chart_title))

        self.hint = ttk.Label(form, wraplength=330, justify="left", foreground="#555555")
        self.hint.grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 6))
        ttk.Checkbutton(form, text="porównaj dane przed i po czyszczeniu", variable=self.compare).grid(
            row=9, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(form, text="pokaż wszystkie kolumny (także niepasujące)", variable=self.show_all,
                        command=self.update_fields).grid(row=10, column=0, columnspan=2, sticky="w")
        ttk.Button(form, text="Sprawdź wykres", command=self.check_chart).grid(
            row=11, column=0, columnspan=2, sticky="e", pady=(8, 0))

        self.field_widgets = {
            "x": self.x_box,
            "y": self.y_box,
            "by": self.by_box,
            "bins": self.bins_entry,
            "log_scale": self.log_check,
            "method": self.method_box,
        }

    def refresh(self) -> None:
        self.update_fields()
        self.result["text"] = ""

    def update_fields(self, event: object = None) -> None:
        """Włącza pola potrzebne dla rodzaju wykresu i wypełnia listy kolumn z bieżących danych."""
        kind = key_for_label(CHART_KINDS, self.kind.get())
        active = CHART_FIELDS[kind]
        for name, widget in self.field_widgets.items():
            set_enabled(widget, name in active)

        if self.app.session is None:
            frame = pd.DataFrame()
        else:
            frame = self.app.session.current
        choices = chart_column_choices(frame, kind, self.show_all.get())
        set_choices(self.x_box, self.x, choices.get("x", []))
        set_choices(self.y_box, self.y, choices.get("y", []))
        set_choices(self.by_box, self.by, choices.get("by", []))
        if kind == "scatter":
            self.pick_y_different_from_x()
        self.hint["text"] = CHART_HINTS[kind]

    def pick_y_different_from_x(self) -> None:
        """Wykres punktowy potrzebuje dwóch różnych kolumn, więc Y nie powtarza domyślnie X."""
        if self.y.get() != self.x.get():
            return
        for column in self.y_box["values"]:
            if column != self.x.get():
                self.y.set(column)
                return

    def chart_spec(self) -> ChartSpec:
        return chart_spec_from_form(self.kind.get(), self.x.get(), self.y.get(), self.by.get(), self.bins.get(),
                                    self.log_scale.get(), self.method.get(), self.chart_title.get())

    def build_chart(self, session: DataSession) -> Figure:
        """Figure z parametrów formularza. Błąd walidacji -> ChartError z komunikatem."""
        spec = self.chart_spec()
        if self.compare.get():
            return build_comparison_figure(session.raw, session.current, spec)
        return build_figure(session.current, spec)

    def check_chart(self) -> None:
        def check(session: DataSession) -> str:
            self.build_chart(session)
            spec = self.chart_spec()
            return f"Parametry poprawne, wykres „{spec.title or spec.default_title()}” można narysować."

        message = self.app.run_check(check, on_error=self.show_blocked)
        if message is not None:
            self.result["text"] = message

    def show_blocked(self, reason: str) -> None:
        self.result["text"] = f"Wykres zablokowany: {reason}"
