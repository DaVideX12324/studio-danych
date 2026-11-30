"""Lab 8: aplikacja z oknem (Tkinter/ttk).

Przykłady:
    python run_gui.py                                    # puste okno, plik wybiera się przyciskiem
    python run_gui.py data/california_housing_projekt2.csv   # od razu wczytuje plik
"""

from __future__ import annotations

import argparse
import sys
import tkinter as tk
from pathlib import Path

from studio.gui.app import StudioApp


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Studio jakości i wizualizacji danych (okno).")
    parser.add_argument("input", nargs="?", type=Path, help="plik CSV do wczytania na starcie (opcjonalnie)")
    return parser.parse_args(argv)


def enable_sharp_text_on_windows() -> None:
    """Na Windows ze skalowaniem ekranu (np. 150%) okno Tk bez tego jest rozmyte."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (ImportError, AttributeError, OSError):
        pass  # inny system albo starszy Windows: zostaje domyślne skalowanie


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    enable_sharp_text_on_windows()
    root = tk.Tk()
    app = StudioApp(root)
    if args.input is not None:
        app.load_file(args.input)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
