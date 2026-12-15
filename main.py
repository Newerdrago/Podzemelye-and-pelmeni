"""Точка входа «Подземелья и пельменей»: python main.py (или python -m game)."""

from __future__ import annotations

import sys

from game.engine import main


def _parse_args(argv: list[str]) -> tuple[str | None, bool]:
    """Возвращает (тема, автозапуск) по флагам командной строки."""
    theme = None
    autostart = False
    for arg in argv:
        if arg in ("--light", "--светлая", "--светло"):
            theme = "light"
        elif arg in ("--dark", "--тёмная", "--темная", "--темно"):
            theme = "dark"
        elif arg in ("--auto", "--start", "--autostart", "--играть"):
            autostart = True
    return theme, autostart


if __name__ == "__main__":
    theme, autostart = _parse_args(sys.argv[1:])
    sys.exit(main(theme=theme, autostart=autostart))
