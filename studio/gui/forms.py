"""Zamiana tekstu z pól formularza na parametry operacji i wykresów.

Bez Tkintera: funkcje dostają zwykłe napisy, więc można je testować bez okna.
Każdy błąd wpisu kończy się ValueError z komunikatem, który GUI pokazuje użytkownikowi.
"""

from __future__ import annotations

import math

import pandas as pd

from ..charts import CHART_KINDS, ChartSpec, category_chart_columns, numeric_chart_columns
from ..profiling import is_numeric_column, looks_like_identifier
from ..rules import RangeRule, iqr_bounds, iqr_mask

# Pole wyboru, które można zostawić puste (np. oś Y wykresu słupkowego).
NONE_CHOICE = "(brak)"

# Napisy w listach rozwijanych -> nazwy używane w kodzie.
FILL_LABELS = {
    "median": "mediana",
    "mean": "średnia",
    "mode": "najczęstsza wartość",
    "constant": "stała wartość",
    "drop": "usuń rekordy z brakiem",
}
RANGE_ACTION_LABELS = {
    "flag": "tylko oznacz (nowa kolumna)",
    "nan": "zamień na brak",
    "drop": "usuń rekordy",
    "clip": "przytnij do granicy",
}
OUTLIER_ACTION_LABELS = {
    "flag": "oznacz (nowa kolumna)",
    "report": "tylko policz",
    "clip": "przytnij do granic IQR",
    "drop": "usuń rekordy",
}
METHOD_LABELS = {
    "pearson": "Pearson (zależność liniowa)",
    "spearman": "Spearman (zależność monotoniczna)",
}

# Które pola formularza wykresu mają znaczenie dla danego rodzaju.
CHART_FIELDS = {
    "histogram": ["x", "bins", "log_scale"],
    "scatter": ["x", "y", "log_scale"],
    "box": ["x", "by", "bins", "log_scale"],
    "bar": ["x", "y", "bins"],
    "correlation": ["method"],
}
CHART_HINTS = {
    "histogram": "X: kolumna liczbowa. Przedziały: liczba słupków (puste = dobrana automatycznie).",
    "scatter": "X i Y: dwie różne kolumny liczbowe.",
    "box": "X: kolumna liczbowa. Grupy: opcjonalnie osobne pudełko dla każdej kategorii; "
           "kolumnę liczbową w grupach trzeba podzielić na przedziały.",
    "bar": "X: kategorie (kolumnę liczbową trzeba podzielić na przedziały). "
           "Y: opcjonalnie, wtedy słupek = średnia Y; bez Y słupek = liczba rekordów.",
    "correlation": "Wszystkie kolumny liczbowe oprócz identyfikatorów. Korelacja to współwystępowanie, "
                   "a nie dowód przyczyny.",
}


def key_for_label(labels: dict[str, str], label: str) -> str:
    """Odwrotność słownika napisów: 'mediana' -> 'median'."""
    for key, text in labels.items():
        if text == label:
            return key
    raise ValueError(f"Wybierz jedną z opcji: {', '.join(labels.values())}.")


# --- liczby z pól tekstowych ------------------------------------------------------------------


def parse_number(text: str, name: str) -> float | None:
    """'' -> None (pole puste); '12,5' i '12.5' -> 12.5; inny tekst -> ValueError."""
    text = text.strip()
    if text == "":
        return None
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise ValueError(f"Pole „{name}” musi być liczbą (np. 12,5) albo puste, wpisano „{text}”.") from None
    if not math.isfinite(value):
        raise ValueError(f"Pole „{name}” musi być zwykłą liczbą, wpisano „{text}”.")
    return value


def parse_positive_number(text: str, name: str) -> float:
    value = parse_number(text, name)
    if value is None or value <= 0:
        raise ValueError(f"Pole „{name}” musi być liczbą większą od zera.")
    return value


def parse_bins(text: str) -> int | None:
    """Liczba przedziałów: puste pole = brak podziału / wartość automatyczna."""
    text = text.strip()
    if text == "":
        return None
    try:
        bins = int(text)
    except ValueError:
        raise ValueError(f"Liczba przedziałów musi być liczbą całkowitą (np. 5), wpisano „{text}”.") from None
    if bins < 2:
        raise ValueError("Liczba przedziałów musi wynosić co najmniej 2.")
    return bins


def parse_tokens(text: str) -> list[str]:
    """'?, brak ,n/a' -> ['?', 'brak', 'n/a']."""
    tokens = []
    for part in text.split(","):
        part = part.strip()
        if part:
            tokens.append(part)
    if not tokens:
        raise ValueError("Wpisz co najmniej jedno oznaczenie braku, np.: ?, brak")
    return tokens


def optional_choice(value: str) -> str | None:
    if value == "" or value == NONE_CHOICE:
        return None
    return value


def required_choice(value: str, what: str) -> str:
    if optional_choice(value) is None:
        raise ValueError(f"Wybierz {what}.")
    return value


# --- operacje czyszczenia -----------------------------------------------------------------------


def columns_with_missing(frame: pd.DataFrame) -> list[str]:
    result = []
    for column in frame.columns:
        if frame[column].isna().any():
            result.append(column)
    return result


def fill_choices(frame: pd.DataFrame, column: str) -> list[str]:
    """Strategie braków pasujące do typu kolumny (średnia i mediana tylko dla liczb)."""
    if column not in frame.columns:
        return []
    if is_numeric_column(frame[column]):
        keys = ["median", "mean", "mode", "constant", "drop"]
    else:
        keys = ["mode", "constant", "drop"]

    labels = []
    for key in keys:
        labels.append(FILL_LABELS[key])
    return labels


def missing_operation(frame: pd.DataFrame, column: str, strategy_label: str, value_text: str) -> tuple[str, dict]:
    """Zwraca (nazwa operacji, parametry) dla DataSession.apply."""
    column = required_choice(column, "kolumnę z brakami")
    strategy = key_for_label(FILL_LABELS, strategy_label)
    if strategy == "drop":
        return "drop_missing", {"columns": [column]}

    params = {"column": column, "strategy": strategy}
    if strategy == "constant":
        if value_text.strip() == "":
            raise ValueError("Wpisz wartość, którą mają zostać uzupełnione braki.")
        if is_numeric_column(frame[column]):
            params["value"] = parse_number(value_text, "wartość")
        else:
            params["value"] = value_text.strip()
    return "fill_missing", params


def range_rule_from_form(column: str, min_text: str, max_text: str, action_label: str,
                         reason: str = "") -> RangeRule:
    column = required_choice(column, "kolumnę dla reguły zakresu")
    return RangeRule(
        column=column,
        minimum=parse_number(min_text, "min"),
        maximum=parse_number(max_text, "max"),
        action=key_for_label(RANGE_ACTION_LABELS, action_label),
        reason=reason,
    )


def range_preview(frame: pd.DataFrame, rule: RangeRule) -> str:
    """Ile rekordów łamie regułę. Tylko liczy, niczego nie zmienia."""
    count = int(rule.violations(frame).sum())
    return f"{rule.describe()}: poza zakresem {count} z {len(frame)} rekordów."


def outlier_preview(frame: pd.DataFrame, column: str, factor: float) -> str:
    """Granice IQR i liczba wartości odstających. Tylko liczy, niczego nie zmienia."""
    column = required_choice(column, "kolumnę do sprawdzenia")
    bounds = iqr_bounds(frame[column], factor)
    if bounds is None:
        return f"{column}: IQR = 0 albo brak liczb, nie da się wskazać wartości odstających."
    lower, upper = bounds
    count = int(iqr_mask(frame[column], factor).sum())
    return f"{column}: granice IQR × {factor:g} = [{lower:.4g}, {upper:.4g}], poza nimi {count} rekordów."


# --- wykres -------------------------------------------------------------------------------------


def kind_labels() -> list[str]:
    return list(CHART_KINDS.values())


def without_identifiers(columns: list[str]) -> list[str]:
    result = []
    for column in columns:
        if not looks_like_identifier(column):
            result.append(column)
    return result


def chart_column_choices(frame: pd.DataFrame, kind: str, show_all: bool = False) -> dict[str, list[str]]:
    """Listy kolumn dla pól X, Y i Grupy, dobrane do rodzaju wykresu i typów kolumn.

    show_all=True: wszystkie kolumny (np. żeby pokazać, że zła kolumna jest blokowana z komunikatem).
    Pola opcjonalne (Y słupkowego, Grupy pudełkowego) zaczynają się od NONE_CHOICE.
    """
    if show_all:
        numeric = list(frame.columns)
        groups = list(frame.columns)
    else:
        # Numer rekordu (id, lp) niczego nie mierzy, więc nie jest podpowiadany.
        numeric = without_identifiers(numeric_chart_columns(frame))
        groups = without_identifiers(category_chart_columns(frame))
        for column in numeric:
            if column not in groups:
                groups.append(column)  # kolumna liczbowa jako grupy: po podziale na przedziały

    if kind == "histogram":
        return {"x": numeric}
    if kind == "scatter":
        return {"x": numeric, "y": numeric}
    if kind == "box":
        return {"x": numeric, "by": [NONE_CHOICE] + groups}
    if kind == "bar":
        return {"x": groups, "y": [NONE_CHOICE] + numeric}
    return {}


def chart_spec_from_form(kind_label: str, x: str, y: str, by: str, bins_text: str, log_scale: bool,
                         method_label: str, title: str) -> ChartSpec:
    """Parametry z formularza -> ChartSpec. Pola, które dla danego rodzaju nie mają znaczenia, są pomijane."""
    kind = key_for_label(CHART_KINDS, kind_label)
    fields = CHART_FIELDS[kind]
    params = {"kind": kind}
    if "x" in fields:
        params["x"] = optional_choice(x)
    if "y" in fields:
        params["y"] = optional_choice(y)
    if "by" in fields:
        params["by"] = optional_choice(by)
    if "bins" in fields:
        params["bins"] = parse_bins(bins_text)
    if "log_scale" in fields:
        params["log_scale"] = log_scale
    if "method" in fields:
        params["method"] = key_for_label(METHOD_LABELS, method_label)
    if title.strip():
        params["title"] = title.strip()
    return ChartSpec(**params)
