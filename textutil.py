"""Утилиты для аккуратной работы с шириной текста в консоли.

Учитывает «широкие» символы (эмодзи, CJK), потому что они занимают два
знакоместа, и умеет определять реальную ширину терминала, чтобы весь текст
влезал в окно.
"""

from __future__ import annotations

import os
import re
import shutil
import unicodedata

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# В этих пределах верстаем интерфейс: уже 24 колонок — совсем нечитаемо,
# шире 100 — строки становятся трудночитаемыми на широких экранах.
MIN_WIDTH = 24
MAX_WIDTH = 100


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def char_width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    """Ширина строки в знакоместах терминала (без ANSI-кодов)."""
    return sum(char_width(ch) for ch in strip_ansi(text))


def term_size() -> tuple[int, int]:
    """Реальный размер терминала (колонки, строки).

    Сначала пробуем узнать у самого терминала (учитывает изменение окна),
    затем — переменные окружения, затем разумный дефолт.
    """
    try:
        size = os.get_terminal_size()
        if size.columns > 0 and size.lines > 0:
            return size.columns, size.lines
    except OSError:
        pass

    env_cols = os.environ.get("COLUMNS", "")
    env_rows = os.environ.get("LINES", "")
    if env_cols.isdigit() and env_rows.isdigit():
        return int(env_cols), int(env_rows)

    try:
        size = shutil.get_terminal_size((80, 24))
        return size.columns, size.lines
    except (OSError, ValueError):
        return 80, 24


def screen_width() -> int:
    """Ширина терминала в колонках, ограниченная разумными пределами."""
    return max(MIN_WIDTH, min(term_size()[0], MAX_WIDTH))


def screen_height() -> int:
    """Высота терминала в строках (минимум 12, чтобы не ломать вёрстку)."""
    return max(12, term_size()[1])


def pad_right(text: str, width: int) -> str:
    return text + " " * max(0, width - display_width(text))


def center(text: str, width: int) -> str:
    pad = max(0, width - display_width(text))
    left = pad // 2
    return " " * left + text + " " * (pad - left)


def truncate(text: str, width: int, ellipsis: str = "…") -> str:
    """Обрезает строку до ширины, добавляя многоточие."""
    if display_width(text) <= width:
        return text
    limit = max(1, width - display_width(ellipsis))
    out: list[str] = []
    used = 0
    for ch in strip_ansi(text):
        w = char_width(ch)
        if used + w > limit:
            break
        out.append(ch)
        used += w
    return "".join(out) + ellipsis


def wrap_display(text: str, width: int) -> list[str]:
    """Перенос по словам с учётом реальной ширины (эмодзи = 2 колонки)."""
    width = max(4, width)
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        if display_width(candidate) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        # Слишком длинное слово — режем по ширине.
        while display_width(word) > width:
            cut = ""
            while word and display_width(cut + word[0]) <= width:
                cut += word[0]
                word = word[1:]
            lines.append(cut)
        current = word
    if current:
        lines.append(current)
    return lines


def wrap(text: str, width: int | None = None, *, indent: str = "") -> str:
    """Переносит текст по словам, сохраняя существующие переводы строк."""
    width = width or screen_width()
    available = max(10, width - display_width(indent))
    lines: list[str] = []
    for raw_line in text.splitlines():
        if not raw_line.strip():
            lines.append("")
            continue
        lines.extend(indent + part for part in wrap_display(raw_line, available))
    return "\n".join(lines)


def hanging(label: str, text: str, width: int | None = None, *, indent: int = 4) -> list[str]:
    """Строки вида `1. Название — описание` с висячим отступом.

    Первая строка начинается с label, продолжения выравниваются по indent.
    """
    width = width or screen_width()
    pad = " " * indent
    cont = pad + "  "
    full = f"{label} — {text}" if text else label
    # Первая строка начинается с pad, продолжения — с pad + два пробела,
    # поэтому переносим по самой узкой из доступных ширин.
    wrapped = wrap_display(full, max(10, width - display_width(cont)))
    out = [pad + wrapped[0]]
    out.extend(cont + part for part in wrapped[1:])
    return out
