"""Zakładka czyszczenia: operacje z parametrami wybranymi przez użytkownika i dziennik zmian.

Każdy przycisk "Zastosuj" przekazuje do aplikacji funkcję operation(session) -> opis.
Aplikacja wykonuje ją na kopii sesji, więc błąd w parametrach nie zostawia danych zmienionych w połowie.
Przyciski "Policz" tylko liczą (np. naruszenia reguły) i niczego nie zmieniają.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import TYPE_CHECKING

import pandas as pd

from ..pipeline import PipelineConfig, run_pipeline
from ..profiling import find_text_tokens, numeric_like_columns
from ..session import DataSession
from .display import audit_table, entry_summary, format_count
from .forms import (OUTLIER_ACTION_LABELS, RANGE_ACTION_LABELS, columns_with_missing, fill_choices,
                    key_for_label, missing_operation, outlier_preview, parse_positive_number, parse_tokens,
                    range_preview, range_rule_from_form, required_choice)
from .widgets import Table, form_row, set_choices

if TYPE_CHECKING:
    from .app import StudioApp


class CleaningTab:
    title = "Czyszczenie"

    def __init__(self, parent: tk.Misc, app: StudioApp) -> None:
        self.app = app
        self.frame = ttk.Frame(parent, padding=8)
        self.reason = self.new_text("")

        top = ttk.Frame(self.frame)
        top.pack(fill="x")
        ttk.Label(top, text="Uzasadnienie następnej operacji (trafia do dziennika):").pack(side="left")
        ttk.Entry(top, textvariable=self.reason).pack(side="left", fill="x", expand=True, padx=(6, 0))

        forms = ttk.Frame(self.frame)
        forms.pack(fill="x", pady=8)
        forms.columnconfigure(0, weight=1, uniform="forms")
        forms.columnconfigure(1, weight=1, uniform="forms")
        left = ttk.Frame(forms)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ttk.Frame(forms)
        right.grid(row=0, column=1, sticky="nsew")

        self.build_duplicates(left)
        self.build_tokens(left)
        self.build_missing(left)
        self.build_range(right)
        self.build_outliers(right)
        self.build_session_buttons(right)

        ttk.Label(self.frame, text="Dziennik operacji (ślad zmian)").pack(anchor="w")
        self.log_table = Table(self.frame, height=7)
        self.log_table.frame.pack(fill="both", expand=True)

    def new_text(self, value: str) -> tk.StringVar:
        return tk.StringVar(master=self.frame, value=value)

    # --- budowa formularzy --------------------------------------------------------------------

    def build_duplicates(self, parent: ttk.Frame) -> None:
        box = ttk.LabelFrame(parent, text="Duplikaty", padding=6)
        box.pack(fill="x", pady=(0, 6))
        ttk.Label(box, text="Klucz: zaznacz kolumny (bez zaznaczenia = tylko pełne duplikaty)").pack(anchor="w")
        self.key_list = tk.Listbox(box, selectmode="multiple", height=4, exportselection=False)
        self.key_list.pack(fill="x")
        ttk.Button(box, text="Usuń duplikaty", command=self.apply_duplicates).pack(anchor="e", pady=(4, 0))

    def build_tokens(self, parent: ttk.Frame) -> None:
        box = ttk.LabelFrame(parent, text="Tekstowe oznaczenia braku (np. „?”, „brak”)", padding=6)
        box.pack(fill="x", pady=(0, 6))
        box.columnconfigure(1, weight=1)
        self.tokens = self.new_text("")
        form_row(box, 0, "Oznaczenia (po przecinku):", ttk.Entry(box, textvariable=self.tokens))
        self.tokens_found = ttk.Label(box, wraplength=500, justify="left")
        self.tokens_found.grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Button(box, text="Zamień na braki (NaN)", command=self.apply_tokens).grid(
            row=2, column=1, sticky="e", pady=(4, 0))

    def build_missing(self, parent: ttk.Frame) -> None:
        box = ttk.LabelFrame(parent, text="Braki danych", padding=6)
        box.pack(fill="x", pady=(0, 6))
        box.columnconfigure(1, weight=1)
        self.missing_column = self.new_text("")
        self.fill_strategy = self.new_text("")
        self.fill_value = self.new_text("")

        self.missing_box = ttk.Combobox(box, textvariable=self.missing_column, state="readonly")
        self.missing_box.bind("<<ComboboxSelected>>", self.update_fill_choices)
        self.strategy_box = ttk.Combobox(box, textvariable=self.fill_strategy, state="readonly")
        form_row(box, 0, "Kolumna z brakami:", self.missing_box)
        form_row(box, 1, "Strategia:", self.strategy_box)
        form_row(box, 2, "Wartość (dla stałej):", ttk.Entry(box, textvariable=self.fill_value))
        ttk.Button(box, text="Zastosuj", command=self.apply_missing).grid(row=3, column=1, sticky="e", pady=(4, 0))

    def build_range(self, parent: ttk.Frame) -> None:
        box = ttk.LabelFrame(parent, text="Reguła zakresu poprawnych wartości", padding=6)
        box.pack(fill="x", pady=(0, 6))
        box.columnconfigure(1, weight=1)
        self.range_column = self.new_text("")
        self.range_min = self.new_text("")
        self.range_max = self.new_text("")
        self.range_action = self.new_text(RANGE_ACTION_LABELS["flag"])

        self.range_box = ttk.Combobox(box, textvariable=self.range_column, state="readonly")
        action_box = ttk.Combobox(box, textvariable=self.range_action, state="readonly",
                                  values=list(RANGE_ACTION_LABELS.values()))
        form_row(box, 0, "Kolumna:", self.range_box)
        form_row(box, 1, "Min (puste = bez granicy):", ttk.Entry(box, textvariable=self.range_min))
        form_row(box, 2, "Max (puste = bez granicy):", ttk.Entry(box, textvariable=self.range_max))
        form_row(box, 3, "Co zrobić z naruszeniami:", action_box)
        self.range_info = ttk.Label(box, wraplength=500, justify="left")
        self.range_info.grid(row=4, column=0, columnspan=2, sticky="w")
        self.add_buttons(box, 5, self.count_range, self.apply_range)

    def build_outliers(self, parent: ttk.Frame) -> None:
        box = ttk.LabelFrame(parent, text="Wartości odstające (metoda IQR)", padding=6)
        box.pack(fill="x", pady=(0, 6))
        box.columnconfigure(1, weight=1)
        self.outlier_column = self.new_text("")
        self.outlier_factor = self.new_text("1,5")
        self.outlier_action = self.new_text(OUTLIER_ACTION_LABELS["flag"])

        self.outlier_box = ttk.Combobox(box, textvariable=self.outlier_column, state="readonly")
        action_box = ttk.Combobox(box, textvariable=self.outlier_action, state="readonly",
                                  values=list(OUTLIER_ACTION_LABELS.values()))
        form_row(box, 0, "Kolumna:", self.outlier_box)
        form_row(box, 1, "Współczynnik IQR:", ttk.Entry(box, textvariable=self.outlier_factor))
        form_row(box, 2, "Co zrobić z odstającymi:", action_box)
        self.outlier_info = ttk.Label(box, wraplength=500, justify="left")
        self.outlier_info.grid(row=3, column=0, columnspan=2, sticky="w")
        self.add_buttons(box, 4, self.count_outliers, self.apply_outliers)

    def add_buttons(self, box: ttk.LabelFrame, row: int, count_command, apply_command) -> None:
        buttons = ttk.Frame(box)
        buttons.grid(row=row, column=0, columnspan=2, sticky="e", pady=(4, 0))
        ttk.Button(buttons, text="Policz (bez zmian)", command=count_command).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Zastosuj", command=apply_command).pack(side="left")

    def build_session_buttons(self, parent: ttk.Frame) -> None:
        box = ttk.LabelFrame(parent, text="Cała sesja", padding=6)
        box.pack(fill="x")
        ttk.Button(box, text="Uruchom konfigurację z pliku JSON…", command=self.choose_config).pack(side="left")
        ttk.Button(box, text="Przywróć dane surowe", command=self.reset).pack(side="right")

    # --- odświeżanie po zmianie danych --------------------------------------------------------

    def refresh(self) -> None:
        session = self.app.session
        if session is None:
            frame = pd.DataFrame()
            entries = []
        else:
            frame = session.current
            entries = session.audit_log

        self.refresh_key_list(frame)
        self.refresh_tokens(frame)
        set_choices(self.missing_box, self.missing_column, columns_with_missing(frame))
        self.update_fill_choices()
        set_choices(self.range_box, self.range_column, numeric_like_columns(frame))
        set_choices(self.outlier_box, self.outlier_column, numeric_like_columns(frame))
        self.range_info["text"] = ""
        self.outlier_info["text"] = ""
        self.log_table.show(*audit_table(entries))

    def refresh_key_list(self, frame: pd.DataFrame) -> None:
        """Lista kolumn klucza; zaznaczenie zostaje dla kolumn, które nadal istnieją."""
        selected = self.selected_key_columns() or []
        self.key_list.delete(0, "end")
        for position, column in enumerate(frame.columns):
            self.key_list.insert("end", str(column))
            if str(column) in selected:
                self.key_list.selection_set(position)

    def refresh_tokens(self, frame: pd.DataFrame) -> None:
        found = []
        for tokens in find_text_tokens(frame).values():
            for token in tokens:
                if token not in found:
                    found.append(token)
        if found:
            self.tokens.set(", ".join(found))
            self.tokens_found["text"] = f"W kolumnach liczbowych wykryto: {', '.join(found)}"
        else:
            self.tokens.set("")
            self.tokens_found["text"] = ("W kolumnach liczbowych nie wykryto tekstowych oznaczeń braku "
                                         "(można wpisać własne, np. dla kolumn tekstowych).")

    def update_fill_choices(self, event: object = None) -> None:
        session = self.app.session
        if session is None:
            choices = []
        else:
            choices = fill_choices(session.current, self.missing_column.get())
        set_choices(self.strategy_box, self.fill_strategy, choices)

    def selected_key_columns(self) -> list[str] | None:
        """Zaznaczone kolumny klucza albo None (= pełne duplikaty)."""
        columns = []
        for position in self.key_list.curselection():
            columns.append(self.key_list.get(position))
        if not columns:
            return None
        return columns

    # --- operacje -----------------------------------------------------------------------------

    def run(self, operation) -> None:
        """Wykonuje operację przez aplikację; po sukcesie czyści uzasadnienie (dotyczyło tej operacji)."""
        if self.app.run_operation(operation):
            self.reason.set("")

    def apply_duplicates(self) -> None:
        subset = self.selected_key_columns()
        reason = self.reason.get().strip()

        def operation(session: DataSession) -> str:
            return entry_summary(session.apply("drop_duplicates", reason, subset=subset))

        self.run(operation)

    def apply_tokens(self) -> None:
        reason = self.reason.get().strip()

        def operation(session: DataSession) -> str:
            tokens = parse_tokens(self.tokens.get())
            return entry_summary(session.apply("normalize_missing_tokens", reason, tokens=tokens))

        self.run(operation)

    def apply_missing(self) -> None:
        reason = self.reason.get().strip()

        def operation(session: DataSession) -> str:
            name, params = missing_operation(session.current, self.missing_column.get(),
                                             self.fill_strategy.get(), self.fill_value.get())
            return entry_summary(session.apply(name, reason, **params))

        self.run(operation)

    def range_rule(self):
        return range_rule_from_form(self.range_column.get(), self.range_min.get(), self.range_max.get(),
                                    self.range_action.get(), self.reason.get().strip())

    def count_range(self) -> None:
        def check(session: DataSession) -> str:
            return range_preview(session.current, self.range_rule())

        message = self.app.run_check(check)
        if message:
            self.range_info["text"] = message

    def apply_range(self) -> None:
        reason = self.reason.get().strip()

        def operation(session: DataSession) -> str:
            return entry_summary(session.apply("apply_range_rule", reason, rule=self.range_rule()))

        self.run(operation)

    def outlier_factor_value(self) -> float:
        return parse_positive_number(self.outlier_factor.get(), "współczynnik IQR")

    def count_outliers(self) -> None:
        def check(session: DataSession) -> str:
            return outlier_preview(session.current, self.outlier_column.get(), self.outlier_factor_value())

        message = self.app.run_check(check)
        if message:
            self.outlier_info["text"] = message

    def apply_outliers(self) -> None:
        reason = self.reason.get().strip()

        def operation(session: DataSession) -> str:
            column = required_choice(self.outlier_column.get(), "kolumnę do sprawdzenia")
            action = key_for_label(OUTLIER_ACTION_LABELS, self.outlier_action.get())
            entry = session.apply("handle_outliers", reason, column=column, action=action,
                                  factor=self.outlier_factor_value())
            return entry_summary(entry)

        self.run(operation)

    def choose_config(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.frame,
            title="Konfiguracja czyszczenia",
            initialdir=self.app.config_dir,
            filetypes=[("Konfiguracja JSON", "*.json"), ("Wszystkie pliki", "*.*")],
        )
        if path:
            self.run_config(Path(path))

    def run_config(self, path: Path) -> None:
        def operation(session: DataSession) -> str:
            config = PipelineConfig.from_json(path)
            rows_before = len(session.current)
            entries = run_pipeline(session, config)
            return (f"Konfiguracja {path.name}: {len(entries)} operacji, rekordy "
                    f"{format_count(rows_before)} → {format_count(len(session.current))}.")

        self.run(operation)

    def reset(self) -> None:
        def operation(session: DataSession) -> str:
            return entry_summary(session.reset())

        self.run(operation)
