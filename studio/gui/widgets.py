"""Małe, wielokrotnie używane elementy okna: tabela z paskami przewijania, lista wyboru, wiersz formularza."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .display import CURRENT, RAW

MIN_COLUMN_WIDTH = 60
MAX_COLUMN_WIDTH = 360
PIXELS_PER_CHARACTER = 7


class Table:
    """Treeview z paskami przewijania. Kolumny ustawiane przy każdym show(), więc pasuje do dowolnych danych."""

    def __init__(self, parent: tk.Misc, height: int = 10) -> None:
        self.frame = ttk.Frame(parent)
        self.tree = ttk.Treeview(self.frame, show="headings", height=height)
        y_scroll = ttk.Scrollbar(self.frame, orient="vertical", command=self.tree.yview)
        x_scroll = ttk.Scrollbar(self.frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=1)

    def show(self, headings: list[str], rows: list[list[str]]) -> None:
        self.tree.delete(*self.tree.get_children())

        column_ids = []
        for position in range(len(headings)):
            column_ids.append(f"c{position}")
        self.tree["columns"] = column_ids

        for position, column_id in enumerate(column_ids):
            self.tree.heading(column_id, text=headings[position], anchor="w")
            width = column_width(headings[position], rows, position)
            self.tree.column(column_id, width=width, minwidth=MIN_COLUMN_WIDTH, stretch=False, anchor="w")

        for row in rows:
            self.tree.insert("", "end", values=row)

    def row_count(self) -> int:
        return len(self.tree.get_children())

    def headings(self) -> list[str]:
        result = []
        for column_id in self.tree["columns"]:
            result.append(self.tree.heading(column_id, "text"))
        return result


def column_width(heading: str, rows: list[list[str]], position: int) -> int:
    """Szerokość kolumny wg najdłuższego tekstu z nagłówka i pierwszych 50 wierszy."""
    longest = len(heading)
    for row in rows[:50]:
        longest = max(longest, len(row[position]))
    width = longest * PIXELS_PER_CHARACTER + 20
    return max(MIN_COLUMN_WIDTH, min(MAX_COLUMN_WIDTH, width))


def set_choices(combobox: ttk.Combobox, variable: tk.StringVar, values: list[str]) -> None:
    """Nowa lista w polu wyboru. Poprzedni wybór zostaje, jeśli nadal jest na liście; inaczej pierwszy element."""
    combobox["values"] = values
    if variable.get() not in values:
        if values:
            variable.set(values[0])
        else:
            variable.set("")


def form_row(parent: tk.Misc, row: int, label: str, widget: tk.Widget) -> None:
    """Etykieta w kolumnie 0, pole w kolumnie 1."""
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 6), pady=2)
    widget.grid(row=row, column=1, sticky="ew", pady=2)


def data_choice_buttons(parent: tk.Misc, variable: tk.StringVar, command) -> None:
    """Przełącznik: dane bieżące / dane surowe."""
    ttk.Radiobutton(parent, text="dane bieżące", value=CURRENT, variable=variable,
                    command=command).pack(side="left")
    ttk.Radiobutton(parent, text="dane surowe (z pliku)", value=RAW, variable=variable,
                    command=command).pack(side="left", padx=(8, 16))
