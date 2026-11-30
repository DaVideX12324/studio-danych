"""Logika formularzy GUI bez okna: zamiana wpisów na parametry, listy kolumn, tabele do wyświetlenia."""

import numpy as np
import pandas as pd
import pytest

from studio.charts import CHART_KINDS, ChartError
from studio.gui.display import audit_table, format_cell, preview_table, profile_table, source_summary, stats_table
from studio.gui.forms import (FILL_LABELS, METHOD_LABELS, NONE_CHOICE, OUTLIER_ACTION_LABELS, RANGE_ACTION_LABELS,
                              chart_column_choices, chart_spec_from_form, columns_with_missing, fill_choices,
                              key_for_label, missing_operation, outlier_preview, parse_bins, parse_number,
                              parse_positive_number, parse_tokens, range_preview, range_rule_from_form)
from studio.profiling import profile_frame
from studio.session import DataSession


@pytest.fixture
def frame():
    return pd.DataFrame({
        "id": [1, 2, 3, 4, 5, 6],
        "miasto": ["A", "B", "A", None, "B", "A"],
        "wiek": [30.0, np.nan, 45.0, 51.0, -5.0, 38.0],
        "stala": [7, 7, 7, 7, 7, 7],
        "dochod": [5.0, 4.0, 6.0, 5.5, 4.5, 95.0],
    })


# --- liczby i teksty z pól ---------------------------------------------------------------------


def test_parse_number_accepts_comma_and_dot_and_empty():
    assert parse_number("12,5", "min") == 12.5
    assert parse_number(" 3.25 ", "min") == 3.25
    assert parse_number("", "min") is None


@pytest.mark.parametrize("text", ["abc", "1,2,3", "nan", "inf"])
def test_parse_number_rejects_non_numbers_with_field_name(text):
    with pytest.raises(ValueError, match="„max”"):
        parse_number(text, "max")


def test_parse_positive_number_rejects_zero_and_empty():
    assert parse_positive_number("1,5", "współczynnik IQR") == 1.5
    for text in ["0", "-1", ""]:
        with pytest.raises(ValueError, match="większą od zera"):
            parse_positive_number(text, "współczynnik IQR")


def test_parse_bins():
    assert parse_bins("") is None
    assert parse_bins("5") == 5
    with pytest.raises(ValueError, match="całkowitą"):
        parse_bins("2.5")
    with pytest.raises(ValueError, match="co najmniej 2"):
        parse_bins("1")


def test_parse_tokens_splits_and_trims():
    assert parse_tokens("?, brak ,, n/a") == ["?", "brak", "n/a"]
    with pytest.raises(ValueError, match="co najmniej jedno"):
        parse_tokens(" , ")


def test_key_for_label_round_trip_and_error():
    assert key_for_label(FILL_LABELS, "mediana") == "median"
    with pytest.raises(ValueError, match="Wybierz jedną z opcji"):
        key_for_label(FILL_LABELS, "coś innego")


# --- operacje czyszczenia ----------------------------------------------------------------------


def test_columns_with_missing(frame):
    assert columns_with_missing(frame) == ["miasto", "wiek"]


def test_fill_choices_depend_on_column_type(frame):
    numeric = fill_choices(frame, "wiek")
    text = fill_choices(frame, "miasto")
    assert FILL_LABELS["median"] in numeric and FILL_LABELS["mean"] in numeric
    assert FILL_LABELS["median"] not in text and FILL_LABELS["mode"] in text
    assert fill_choices(frame, "nie_ma_takiej") == []


def test_missing_operation_builds_session_parameters(frame):
    assert missing_operation(frame, "wiek", FILL_LABELS["median"], "") == (
        "fill_missing", {"column": "wiek", "strategy": "median"})
    assert missing_operation(frame, "wiek", FILL_LABELS["drop"], "") == ("drop_missing", {"columns": ["wiek"]})
    # stała: liczba dla kolumny liczbowej, tekst dla tekstowej
    assert missing_operation(frame, "wiek", FILL_LABELS["constant"], "0,5")[1]["value"] == 0.5
    assert missing_operation(frame, "miasto", FILL_LABELS["constant"], " nieznane ")[1]["value"] == "nieznane"


def test_missing_operation_errors(frame):
    with pytest.raises(ValueError, match="Wybierz kolumnę"):
        missing_operation(frame, "", FILL_LABELS["median"], "")
    with pytest.raises(ValueError, match="Wpisz wartość"):
        missing_operation(frame, "wiek", FILL_LABELS["constant"], "  ")
    with pytest.raises(ValueError, match="liczbą"):
        missing_operation(frame, "wiek", FILL_LABELS["constant"], "dużo")


def test_range_rule_from_form_and_preview_do_not_change_data(frame):
    original = frame.copy()
    rule = range_rule_from_form("wiek", "0", "", RANGE_ACTION_LABELS["nan"], "wiek nie może być ujemny")
    assert rule.minimum == 0 and rule.maximum is None and rule.action == "nan"
    assert "poza zakresem 1 z 6" in range_preview(frame, rule)
    pd.testing.assert_frame_equal(frame, original)


def test_range_rule_from_form_errors():
    with pytest.raises(ValueError, match="Wybierz kolumnę"):
        range_rule_from_form("", "0", "1", RANGE_ACTION_LABELS["flag"])
    with pytest.raises(ValueError, match="co najmniej jedną granicę"):
        range_rule_from_form("wiek", "", "", RANGE_ACTION_LABELS["flag"])
    with pytest.raises(ValueError, match="większe niż max"):
        range_rule_from_form("wiek", "10", "5", RANGE_ACTION_LABELS["flag"])


def test_outlier_preview_counts_and_handles_constant_column(frame):
    assert "poza nimi 1 rekordów" in outlier_preview(frame, "dochod", 1.5)
    assert "IQR = 0" in outlier_preview(frame, "stala", 1.5)
    assert set(OUTLIER_ACTION_LABELS) == {"report", "flag", "clip", "drop"}


# --- wykres ------------------------------------------------------------------------------------


def test_chart_choices_match_column_types(frame):
    histogram = chart_column_choices(frame, "histogram")
    # stała kolumna i tekst nie trafiają na listę kolumn liczbowych
    assert "stala" not in histogram["x"]
    assert "miasto" not in histogram["x"]
    assert "dochod" in histogram["x"]
    assert "id" not in histogram["x"]  # identyfikator nie jest podpowiadany

    bar = chart_column_choices(frame, "bar")
    assert bar["x"][0] == "miasto"  # najpierw kolumny z kategoriami
    assert bar["y"][0] == NONE_CHOICE  # oś Y słupkowego jest opcjonalna
    assert chart_column_choices(frame, "correlation") == {}


def test_chart_choices_show_all_lists_every_column(frame):
    choices = chart_column_choices(frame, "histogram", show_all=True)
    assert choices["x"] == list(frame.columns)


def test_chart_spec_from_form_ignores_fields_of_other_kinds():
    spec = chart_spec_from_form(CHART_KINDS["histogram"], "wiek", "dochod", "miasto", "8", True,
                                METHOD_LABELS["pearson"], "  ")
    assert spec.kind == "histogram" and spec.x == "wiek" and spec.bins == 8 and spec.log_scale
    assert spec.y is None and spec.by is None and spec.title is None

    spec = chart_spec_from_form(CHART_KINDS["bar"], "miasto", NONE_CHOICE, "", "", False,
                                METHOD_LABELS["pearson"], "Mój tytuł")
    assert spec.y is None and spec.title == "Mój tytuł"

    spec = chart_spec_from_form(CHART_KINDS["correlation"], "", "", "", "", False, METHOD_LABELS["spearman"], "")
    assert spec.method == "spearman" and spec.x is None


def test_chart_spec_from_form_missing_column_is_chart_error():
    with pytest.raises(ChartError, match="osi Y"):
        chart_spec_from_form(CHART_KINDS["scatter"], "wiek", "", "", "", False, METHOD_LABELS["pearson"], "")


# --- tabele do wyświetlenia --------------------------------------------------------------------


def test_format_cell():
    assert format_cell(np.nan) == "NaN"
    assert format_cell(None) == "NaN"
    assert format_cell(0.1 + 0.2) == "0.3"
    assert format_cell("Łódź") == "Łódź"


def test_preview_table_limits_rows(frame):
    headings, rows = preview_table(frame, limit=3)
    assert headings == list(frame.columns)
    assert len(rows) == 3
    assert rows[1][2] == "NaN"


def test_profile_and_stats_tables(frame):
    profile = profile_frame(frame)
    headings, rows = profile_table(profile)
    assert headings[0] == "kolumna" and len(rows) == 5
    assert rows[2][:3] == ["wiek", "float64", "1"]

    headings, rows = stats_table(profile)
    assert "mediana" in headings
    assert [row[0] for row in rows] == ["id", "wiek", "stala", "dochod"]


def test_audit_table_and_source_summary(frame):
    session = DataSession(frame)
    session.apply("drop_duplicates", "test")
    headings, rows = audit_table(session.audit_log)
    assert rows == [["1", "drop_duplicates", "6", "6", "0", rows[0][5], "test"]]
    assert source_summary(session) == "6 rekordów × 5 kolumn"
