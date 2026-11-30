"""Główne okno aplikacji.

Cały stan aplikacji to atrybuty obiektu StudioApp (bez zmiennych globalnych):
    session - DataSession z danymi surowymi, bieżącymi i dziennikiem albo None przed wczytaniem pliku.
Zakładki nie przechowują własnej kopii danych: przy odświeżeniu czytają app.session.

Zasady obsługi błędów:
- błędny plik: komunikat, poprzednia sesja zostaje bez zmian,
- błędne parametry operacji: komunikat, operacja wykonywana jest na kopii sesji, więc dane zostają bez zmian,
- po każdej udanej zmianie danych wszystkie zakładki odświeżają listy kolumn i tabele.
"""

from __future__ import annotations

import copy
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont
from typing import Callable

from ..loader import LoadError
from ..session import DataSession
from .chart_tab import ChartTab
from .cleaning_tab import CleaningTab
from .data_tabs import PreviewTab, ProfileTab
from .display import source_summary

PROJECT_DIR = Path(__file__).resolve().parents[2]

Operation = Callable[[DataSession], str]


def error_text(error: Exception) -> str:
    """LoadError i ValueError (także ChartError) niosą komunikat dla użytkownika; inne błędy dostają nazwę typu."""
    if isinstance(error, (LoadError, ValueError)):
        return str(error)
    return f"Nieoczekiwany błąd ({type(error).__name__}): {error}"


class StudioApp:
    def __init__(self, root: tk.Tk | tk.Toplevel, show_error: Callable[[str], None] | None = None) -> None:
        self.root = root
        self.session: DataSession | None = None
        self.data_dir = PROJECT_DIR / "data"
        self.config_dir = PROJECT_DIR / "config"

        # Testy podstawiają własną funkcję zamiast okna z komunikatem.
        if show_error is None:
            self.show_error = self.error_dialog
        else:
            self.show_error = show_error

        self.skip_bad_lines = tk.BooleanVar(master=root, value=False)
        self.file_info = tk.StringVar(master=root, value="Nie wczytano pliku.")
        self.status = tk.StringVar(master=root, value="Wybierz plik CSV przyciskiem „Otwórz CSV…”.")

        root.title("Studio jakości i wizualizacji danych")
        root.geometry("1280x820")
        root.minsize(960, 600)
        # Wyjątek w obsłudze przycisku nie zamyka okna, ale bez tego użytkownik by go nie zobaczył.
        root.report_callback_exception = self.on_unexpected_error
        self.configure_style()

        self.build_toolbar()
        ttk.Label(root, textvariable=self.status, anchor="w", relief="sunken", padding=(6, 2)).pack(
            side="bottom", fill="x")

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self.preview_tab = PreviewTab(self.notebook, self)
        self.profile_tab = ProfileTab(self.notebook, self)
        self.cleaning_tab = CleaningTab(self.notebook, self)
        self.chart_tab = ChartTab(self.notebook, self)
        self.tabs = [self.preview_tab, self.profile_tab, self.cleaning_tab, self.chart_tab]
        for tab in self.tabs:
            self.notebook.add(tab.frame, text=tab.title)

        self.refresh_views()

    def configure_style(self) -> None:
        style = ttk.Style(self.root)
        default_font = tkfont.nametofont("TkDefaultFont")
        # Wysokość wiersza tabeli w pikselach: przy powiększonej czcionce (skalowanie ekranu) tekst by się ucinał.
        style.configure("Treeview", rowheight=int(default_font.metrics("linespace") * 1.4))
        self.bold_font = default_font.copy()
        self.bold_font.configure(weight="bold")
        style.configure("Bold.TLabel", font=self.bold_font)

    def build_toolbar(self) -> None:
        bar = ttk.Frame(self.root, padding=8)
        bar.pack(side="top", fill="x")
        ttk.Button(bar, text="Otwórz CSV…", command=self.choose_file).pack(side="left")
        ttk.Checkbutton(bar, text="pomijaj wadliwe wiersze", variable=self.skip_bad_lines).pack(
            side="left", padx=(8, 16))
        ttk.Label(bar, textvariable=self.file_info).pack(side="left")

    # --- wczytywanie --------------------------------------------------------------------------

    def choose_file(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Wybierz plik CSV",
            initialdir=self.data_dir,
            filetypes=[("Pliki CSV", "*.csv"), ("Pliki tekstowe", "*.txt"), ("Wszystkie pliki", "*.*")],
        )
        if path:
            self.load_file(Path(path))

    def load_file(self, path: Path) -> bool:
        """Wczytuje plik do nowej sesji. Przy błędzie poprzednia sesja zostaje bez zmian."""
        try:
            new_session = DataSession.from_csv(path, skip_bad_lines=self.skip_bad_lines.get())
        except Exception as error:  # plik pochodzi od użytkownika: każdy błąd odczytu to komunikat, nie awaria
            self.show_error(f"Nie wczytano pliku {Path(path).name}.\n\n{error_text(error)}")
            self.status.set("Plik nie został wczytany, dotychczasowe dane bez zmian.")
            return False

        self.session = new_session
        self.file_info.set(source_summary(new_session))
        self.status.set(f"Wczytano {Path(path).name}.")
        self.refresh_views()
        return True

    # --- zmiany danych ------------------------------------------------------------------------

    def run_operation(self, operation: Operation) -> bool:
        """Wykonuje operację zmieniającą dane; zwraca True, jeśli się udała.

        Operacja dostaje kopię sesji. Dopiero gdy zakończy się bez błędu, kopia zastępuje sesję,
        więc błąd w połowie (np. w trzecim kroku konfiguracji) nie zostawia danych zmienionych w części.
        """
        if self.session is None:
            self.show_error("Najpierw wczytaj plik CSV.")
            return False

        working_copy = copy.deepcopy(self.session)
        try:
            message = operation(working_copy)
        except Exception as error:
            self.show_error(error_text(error))
            return False

        self.session = working_copy
        self.status.set(message)
        self.refresh_views()
        return True

    def run_check(self, check: Operation, on_error: Callable[[str], None] | None = None) -> str | None:
        """Wykonuje sprawdzenie, które niczego nie zmienia (np. policz naruszenia).

        Błąd -> komunikat (i opcjonalnie on_error, np. żeby zakładka pokazała powód u siebie), wynik None.
        """
        if self.session is None:
            self.show_error("Najpierw wczytaj plik CSV.")
            return None
        try:
            return check(self.session)
        except Exception as error:
            message = error_text(error)
            self.show_error(message)
            if on_error is not None:
                on_error(message)
            return None

    def refresh_views(self) -> None:
        for tab in self.tabs:
            tab.refresh()

    # --- komunikaty ---------------------------------------------------------------------------

    def error_dialog(self, message: str) -> None:
        messagebox.showerror("Błąd", message, parent=self.root)

    def on_unexpected_error(self, error_type, error, error_traceback) -> None:
        traceback.print_exception(error_type, error, error_traceback)
        self.show_error(f"{error_text(error)}\n\nAplikacja działa dalej.")
