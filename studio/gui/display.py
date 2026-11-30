"""Tekst do tabel i etykiet GUI: podgląd danych, profil, dziennik operacji. Bez Tkintera."""

from __future__ import annotations

import pandas as pd

from ..profiling import DataProfile, find_text_tokens
from ..session import AuditEntry, DataSession

PREVIEW_ROWS = 200

RAW = "raw"
CURRENT = "current"

STAT_NAMES = {
    "count": "liczba",
    "mean": "średnia",
    "std": "odch. std.",
    "min": "min",
    "25%": "Q1",
    "50%": "mediana",
    "75%": "Q3",
    "max": "max",
}


def chosen_frame(session: DataSession, which: str) -> pd.DataFrame:
    """Dane surowe (RAW) albo bieżące, po dotychczasowych operacjach (CURRENT)."""
    if which == RAW:
        return session.raw
    return session.current


def format_count(number: int) -> str:
    """20244 -> '20 244'."""
    return f"{number:,}".replace(",", " ")


def format_cell(value: object) -> str:
    if pd.isna(value):
        return "NaN"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


SEPARATOR_NAMES = {",": "przecinek", ";": "średnik", "\t": "tabulator"}


def source_summary(session: DataSession) -> str:
    """Jak wczytano plik, np. 'dane.csv: 20 840 rekordów × 9 kolumn, UTF-8, separator: przecinek'."""
    rows, columns = session.raw.shape
    text = f"{format_count(rows)} rekordów × {columns} kolumn"
    info = session.source
    if info is None:
        return text

    name = info.path.replace("\\", "/").split("/")[-1]
    separator = SEPARATOR_NAMES.get(info.separator, repr(info.separator))
    text = f"{name}: {text}, kodowanie {info.encoding}, separator: {separator}, część dziesiętna: '{info.decimal}'"
    if info.skipped_lines:
        text += f", pominięte wadliwe wiersze: {info.skipped_lines}"
    return text


def preview_table(frame: pd.DataFrame, limit: int = PREVIEW_ROWS) -> tuple[list[str], list[list[str]]]:
    """Nagłówki i pierwsze `limit` wierszy jako tekst."""
    headings = []
    for column in frame.columns:
        headings.append(str(column))

    rows = []
    for values in frame.head(limit).itertuples(index=False):
        row = []
        for value in values:
            row.append(format_cell(value))
        rows.append(row)
    return headings, rows


def profile_summary(profile: DataProfile) -> str:
    cells = profile.n_rows * profile.n_cols
    missing = int(profile.columns["missing"].sum())
    missing_pct = 100 * missing / cells if cells else 0
    return (f"Rekordy: {format_count(profile.n_rows)}   Kolumny: {profile.n_cols}   "
            f"Pełne duplikaty: {format_count(profile.duplicate_rows)}   "
            f"Braki: {format_count(missing)} komórek ({missing_pct:.2f}%)")


def tokens_summary(frame: pd.DataFrame) -> str:
    """Tekstowe oznaczenia braku w kolumnach liczbowych, np. "wiek: '?' ×1"."""
    found = find_text_tokens(frame)
    if not found:
        return "Tekstowe oznaczenia braku w kolumnach liczbowych: brak."
    parts = []
    for column, tokens in found.items():
        for token, count in tokens.items():
            parts.append(f"{column}: '{token}' ×{count}")
    return "Tekstowe oznaczenia braku w kolumnach liczbowych: " + ", ".join(parts)


def profile_table(profile: DataProfile) -> tuple[list[str], list[list[str]]]:
    headings = ["kolumna", "typ", "braki", "braki %", "unikalne"]
    rows = []
    for column, info in profile.columns.iterrows():
        rows.append([
            str(column),
            str(info["dtype"]),
            format_count(int(info["missing"])),
            f"{info['missing_pct']:.2f}",
            format_count(int(info["unique"])),
        ])
    return headings, rows


def stats_table(profile: DataProfile) -> tuple[list[str], list[list[str]]]:
    """Statystyki opisowe kolumn liczbowych (wiersz = kolumna danych)."""
    if profile.stats.empty:
        return ["kolumna"], []

    headings = ["kolumna"]
    for name in profile.stats.columns:
        headings.append(STAT_NAMES.get(name, name))

    rows = []
    for column, stats in profile.stats.iterrows():
        row = [str(column)]
        for value in stats:
            row.append(format_cell(float(value)))
        rows.append(row)
    return headings, rows


def audit_table(entries: list[AuditEntry]) -> tuple[list[str], list[list[str]]]:
    headings = ["krok", "operacja", "rekordy przed", "rekordy po", "dotknięte", "szczegóły", "uzasadnienie"]
    rows = []
    for entry in entries:
        rows.append([
            str(entry.step),
            entry.operation,
            format_count(entry.rows_before),
            format_count(entry.rows_after),
            format_count(entry.affected_rows),
            entry.details,
            entry.reason,
        ])
    return headings, rows


def entry_summary(entry: AuditEntry) -> str:
    """Jedno zdanie do paska stanu po wykonaniu operacji."""
    return (f"Krok {entry.step}: {entry.operation} — dotknięte rekordy: {format_count(entry.affected_rows)}, "
            f"rekordy {format_count(entry.rows_before)} → {format_count(entry.rows_after)}. {entry.details}")
