"""Testy okna: prawdziwy Tk (ukryte okno), komunikaty o błędach zbierane do listy zamiast okien dialogowych."""

import tkinter as tk
from pathlib import Path

import pytest

from studio.charts import CHART_KINDS
from studio.gui.app import StudioApp
from studio.gui.forms import FILL_LABELS, RANGE_ACTION_LABELS

DATA = Path(__file__).parent / "data"
CONFIG = Path(__file__).parent.parent / "config"


@pytest.fixture(scope="session")
def tk_root():
    # Jeden Tk na wszystkie testy: wielokrotne tworzenie Tk w jednym procesie na Windows
    # potrafi losowo zawieść ("Can't find a usable init.tcl").
    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(f"brak środowiska graficznego: {error}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def gui(tk_root):
    window = tk.Toplevel(tk_root)
    window.withdraw()
    errors = []
    app = StudioApp(window, show_error=errors.append)
    yield app, errors
    window.destroy()


def write_csv(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_bad_file_shows_message_and_keeps_window(gui):
    app, errors = gui
    assert app.load_file(DATA / "wadliwy_wiersz.csv") is False
    assert app.session is None
    assert "Wadliwy wiersz" in errors[0]
    assert app.root.winfo_exists()


def test_bad_file_keeps_previous_session(gui, tmp_path):
    app, errors = gui
    app.load_file(DATA / "przecinek.csv")
    empty = write_csv(tmp_path, "pusty.csv", "")
    assert app.load_file(empty) is False
    assert "pusty" in errors[0]
    assert list(app.session.raw.columns) == ["miasto", "cena", "powierzchnia"]


def test_bad_line_can_be_skipped_with_checkbox(gui):
    app, errors = gui
    app.skip_bad_lines.set(True)
    assert app.load_file(DATA / "wadliwy_wiersz.csv")
    assert "pominięte wadliwe wiersze: 1" in app.file_info.get()


def test_load_fills_preview_profile_and_column_lists(gui):
    app, errors = gui
    assert app.load_file(DATA / "srednik_cp1250.csv")
    assert errors == []
    assert "separator: średnik" in app.file_info.get()
    assert app.preview_tab.table.row_count() == 4
    assert app.profile_tab.columns_table.row_count() == 3
    assert "Pełne duplikaty: 1" in app.profile_tab.summary["text"]
    assert list(app.chart_tab.x_box["values"]) == ["cena", "powierzchnia"]


def test_controls_refresh_after_loading_other_file(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    app.chart_tab.x.set("wiek")
    assert "wiek" in app.cleaning_tab.range_box["values"]

    app.load_file(DATA / "przecinek.csv")
    # kolumny poprzedniego pliku znikają z list, a wybór przechodzi na kolumnę z nowego pliku
    assert "wiek" not in app.chart_tab.x_box["values"]
    assert app.chart_tab.x.get() == "cena"
    assert "wiek" not in app.cleaning_tab.range_box["values"]
    assert app.cleaning_tab.key_list.get(0, "end") == ("miasto", "cena", "powierzchnia")


def test_chart_kind_change_updates_lists_and_fields(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    tab = app.chart_tab
    tab.kind.set(CHART_KINDS["bar"])
    tab.update_fields()
    assert "miasto" in tab.x_box["values"]
    assert str(tab.y_box["state"]) == "readonly"
    tab.kind.set(CHART_KINDS["correlation"])
    tab.update_fields()
    assert str(tab.x_box["state"]) == "disabled"


def test_constant_column_chart_is_blocked_with_message(gui, tmp_path):
    app, errors = gui
    path = write_csv(tmp_path, "stala.csv", "a,b\n1,5\n2,5\n3,5\n")
    app.load_file(path)
    tab = app.chart_tab
    assert "b" not in tab.x_box["values"]  # domyślnie nie ma jej na liście

    tab.show_all.set(True)
    tab.update_fields()
    tab.x.set("b")
    tab.check_chart()
    assert "stała" in errors[-1]
    assert "zablokowany" in tab.result["text"] and "stała" in tab.result["text"]


def test_scatter_starts_with_two_different_columns(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    tab = app.chart_tab
    tab.kind.set(CHART_KINDS["scatter"])
    tab.update_fields()
    assert tab.x.get() != tab.y.get()
    tab.check_chart()
    assert errors == []


def test_valid_chart_passes_check(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    app.chart_tab.x.set("dochod")
    app.chart_tab.compare.set(True)
    app.chart_tab.check_chart()
    assert errors == []
    assert "Parametry poprawne" in app.chart_tab.result["text"]


def test_operation_without_file_shows_message(gui):
    app, errors = gui
    app.cleaning_tab.apply_duplicates()
    assert errors == ["Najpierw wczytaj plik CSV."]


def test_cleaning_operations_update_log_and_profile(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    tab = app.cleaning_tab

    tab.reason.set("ten sam rekord wpisany dwa razy")
    tab.apply_duplicates()
    assert len(app.session.current) == 7
    assert tab.reason.get() == ""  # uzasadnienie dotyczyło tej jednej operacji
    assert app.session.audit_log[0].reason == "ten sam rekord wpisany dwa razy"

    assert tab.tokens.get() == "?, brak"  # wykryte w danych
    tab.apply_tokens()
    assert "wiek" in tab.missing_box["values"]

    tab.missing_column.set("wiek")
    tab.update_fill_choices()
    tab.fill_strategy.set(FILL_LABELS["median"])
    tab.apply_missing()
    assert app.session.current["wiek"].isna().sum() == 0
    assert tab.log_table.row_count() == 3
    assert errors == []


def test_range_rule_count_does_not_change_data_and_apply_does(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    tab = app.cleaning_tab
    tab.range_column.set("wiek")
    tab.range_min.set("0")
    tab.range_max.set("120")
    tab.range_action.set(RANGE_ACTION_LABELS["flag"])

    tab.count_range()
    assert "poza zakresem 1" in tab.range_info["text"]
    assert app.session.audit_log == []

    tab.apply_range()
    assert "wiek_poza_zakresem" in app.session.current.columns
    assert errors == []


def test_wrong_parameters_leave_data_unchanged(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    tab = app.cleaning_tab
    tab.range_column.set("wiek")
    tab.range_min.set("dużo")
    tab.apply_range()
    assert "„min”" in errors[0]
    assert app.session.audit_log == []

    tab.outlier_factor.set("0")
    tab.apply_outliers()
    assert "większą od zera" in errors[1]


def test_failed_config_is_not_applied_partially(gui):
    app, errors = gui
    app.load_file(DATA / "brudne.csv")
    # konfiguracja California odwołuje się do kolumn, których tu nie ma
    app.cleaning_tab.run_config(CONFIG / "california.json")
    assert "nie ma w pliku" in errors[0]
    assert app.session.audit_log == []

    app.cleaning_tab.run_config(CONFIG / "domyslna.json")
    assert len(app.session.audit_log) > 0
    app.cleaning_tab.reset()
    assert app.session.current.equals(app.session.raw)
