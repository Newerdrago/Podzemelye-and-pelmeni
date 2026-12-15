"""Оформление консоли: тёмная (по умолчанию) и светлая темы.

Тёмная тема не просто «надеется», что у терминала чёрный фон, а реально
задаёт его ANSI-кодами: чёрный фон (`40`) + светлый текст (`37`). Это
работает и в белом cmd/PowerShell, и в любом терминале Linux/macOS.

Переключение:
- переменная окружения `DND_THEME=dark|light`
- флаги командной строки `--dark` / `--light`
"""

from __future__ import annotations

import os
import sys
from typing import Any

BLACK_BG = "\033[40m"
WHITE_FG = "\033[37m"
DEFAULT_BG = "\033[49m"
DEFAULT_FG = "\033[39m"

_THEME_ALIASES = {
    "dark": "dark",
    "тёмная": "dark",
    "темная": "dark",
    "чёрная": "dark",
    "черная": "dark",
    "light": "light",
    "светлая": "light",
    "белая": "light",
}


def current_theme() -> str:
    """Тема из переменной окружения DND_THEME (по умолчанию тёмная)."""
    raw = os.getenv("DND_THEME", "dark").strip().lower()
    return _THEME_ALIASES.get(raw, "dark")


PALETTES: dict[str, dict[str, Any]] = {
    "dark": {
        "ui": {
            # Сброс атрибутов, но с возвратом к чёрному фону и светлому тексту.
            "RESET": "\033[0m" + BLACK_BG + WHITE_FG,
            "BOLD": "\033[1m",
            "DIM": "\033[2m" + WHITE_FG,
            "RED": "\033[91m",
            "GREEN": "\033[92m",
            "YELLOW": "\033[93m",
            "BLUE": "\033[94m",
            "MAGENTA": "\033[95m",
            "CYAN": "\033[96m",
            "BRIGHT_RED": "\033[91m",
            "BRIGHT_GREEN": "\033[92m",
            "BRIGHT_YELLOW": "\033[93m",
            "BRIGHT_CYAN": "\033[96m",
        },
        "dice": {
            "RESET": "\033[0m" + BLACK_BG + WHITE_FG,
            "BOLD": "\033[1m",
            "DIM": "\033[2m" + WHITE_FG,
            "MAGENTA": "\033[95m",
            "CYAN": "\033[96m",
            "YELLOW": "\033[93m",
        },
        "outcomes": {
            "crit_fail": "\033[91m",
            "fail": "\033[91m",
            "success": "\033[92m",
            "good_success": "\033[96m",
            "crit_success": "\033[93m",
        },
    },
    "light": {
        "ui": {
            "RESET": "\033[0m",
            "BOLD": "\033[1m",
            "DIM": "\033[2m",
            "RED": "\033[31m",
            "GREEN": "\033[32m",
            "YELLOW": "\033[33m",
            "BLUE": "\033[34m",
            "MAGENTA": "\033[35m",
            "CYAN": "\033[36m",
            "BRIGHT_RED": "\033[91m",
            "BRIGHT_GREEN": "\033[92m",
            "BRIGHT_YELLOW": "\033[93m",
            "BRIGHT_CYAN": "\033[96m",
        },
        "dice": {
            "RESET": "\033[0m",
            "BOLD": "\033[1m",
            "DIM": "\033[2m",
            "MAGENTA": "\033[95m",
            "CYAN": "\033[36m",
            "YELLOW": "\033[33m",
        },
        "outcomes": {
            "crit_fail": "\033[91m",
            "fail": "\033[31m",
            "success": "\033[32m",
            "good_success": "\033[96m",
            "crit_success": "\033[93m",
        },
    },
}


_active: str | None = None


def active_theme() -> str:
    """Тема, которая реально применена сейчас."""
    return _active or current_theme()


def apply(theme: str | None = None) -> str:
    """Применяет палитру к уже загруженным модулям игры и возвращает имя темы."""
    global _active
    theme = _THEME_ALIASES.get((theme or current_theme()).strip().lower(), "dark")
    _active = theme
    palette = PALETTES[theme]

    for module_name, key in (("game.ui", "ui"), ("game.dice", "dice")):
        module = sys.modules.get(module_name)
        if module is None:
            continue
        for attr, value in palette[key].items():
            setattr(module, attr, value)

    dice = sys.modules.get("game.dice")
    if dice is not None:
        dice.OUTCOME_COLORS = dict(palette["outcomes"])

    return theme


def is_dark() -> bool:
    return active_theme() == "dark"


def background_prefix() -> str:
    """Префикс для закрашивания экрана фоном текущей темы."""
    return BLACK_BG if is_dark() else DEFAULT_BG


def reset_to_background() -> str:
    """ANSI-последовательность «сброс + фон темы» (для ручной заливки)."""
    palette = PALETTES[active_theme()]["ui"]
    return palette["RESET"]

