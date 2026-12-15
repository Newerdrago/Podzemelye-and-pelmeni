"""Console UI helpers (colors, menus, panels)."""

from __future__ import annotations

import os
import sys
import time
from typing import Iterable

from game import textutil as tu
from game import theme as theme_mod
from game.models import PlayerState

# Константы цветов берутся из активной темы (по умолчанию — тёмная).
# Менять их вручную не нужно: см. game/theme.py и переменную DND_THEME.
_PALETTE = theme_mod.PALETTES[theme_mod.current_theme()]["ui"]

RESET = _PALETTE["RESET"]
BOLD = _PALETTE["BOLD"]
DIM = _PALETTE["DIM"]
RED = _PALETTE["RED"]
GREEN = _PALETTE["GREEN"]
YELLOW = _PALETTE["YELLOW"]
BLUE = _PALETTE["BLUE"]
MAGENTA = _PALETTE["MAGENTA"]
CYAN = _PALETTE["CYAN"]
BRIGHT_RED = _PALETTE["BRIGHT_RED"]
BRIGHT_GREEN = _PALETTE["BRIGHT_GREEN"]
BRIGHT_YELLOW = _PALETTE["BRIGHT_YELLOW"]
BRIGHT_CYAN = _PALETTE["BRIGHT_CYAN"]


def enable_windows_ansi() -> None:
    """Best-effort ANSI enable on Windows terminals."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)) == 0:
            return
        ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING)
    except Exception:
        # If it fails, we just keep going; ANSI may still work.
        pass


def clear_screen() -> None:
    """Очищает экран и заливает его фоном активной темы.

    Используем ANSI (а не `clear`/`cls`), потому что так фон сохраняется
    на всём экране — даже если у терминала изначально белый фон.
    """
    # Avoid clearing if output is not a TTY to keep logs readable.
    if not sys.stdout.isatty():
        print("\n" + "=" * term_width() + "\n")
        return
    bg = theme_mod.background_prefix()
    # 2J — очистить экран, H — курсор в начало.
    # 3J (очистку scrollback) не используем: иначе нечего листать вверх.
    sys.stdout.write(f"{bg}\033[2J\033[H")
    sys.stdout.flush()


def term_width() -> int:
    """Ширина под текущее окно терминала (уже ограниченная разумными рамками)."""
    return tu.screen_width()


def term_height() -> int:
    """Высота окна терминала в строках."""
    return tu.screen_height()


def screen_lines() -> int:
    """Сколько строк текста влезает в текущее окно.

    Оставляем одну строку запаса: если бы вывод был ровно по высоте окна,
    терминал прокручивался бы на строку и весь экран «прыгал» вверх.
    """
    return max(6, term_height() - 1)


def hr(char: str = "─", width: int | None = None) -> str:
    return char * (width or term_width())


def paint_background() -> None:
    """Заливает текущий экран фоном темы (тёмный по умолчанию)."""
    if not sys.stdout.isatty():
        return
    bg = theme_mod.background_prefix()
    sys.stdout.write(f"{bg}\033[2J\033[H")
    sys.stdout.flush()


GAME_TITLE = "ПОДЗЕМЕЛЬЕ И ПЕЛЬМЕНИ"
GAME_SUBTITLE = "Проклятие Грибного Короля"


def banner() -> None:
    """Шапка с названием игры, влезающая в любое окно."""
    width = term_width()
    print(f"{BRIGHT_YELLOW}{BOLD}")
    print("╔" + "═" * (width - 2) + "╗")
    inner = width - 4

    if width >= 62:
        art = [
            "██████╗ ███╗   ██╗██████╗    D21",
            "██╔══██╗████╗  ██║██╔══██╗   " + GAME_TITLE,
            "██║  ██║██╔██╗ ██║██║  ██║   " + GAME_SUBTITLE,
            "██████╔╝██║ ╚████║██████╔╝  консольная RPG на d21",
            "╚═════╝ ╚═╝  ╚═══╝╚═════╝",
        ]
    elif width >= 40:
        art = [
            "🎲 " + GAME_TITLE,
            GAME_SUBTITLE,
            "консольная RPG на d21",
        ]
    else:
        art = ["🎲 " + GAME_TITLE, GAME_SUBTITLE]

    for line in art:
        # pad_right считает ширину эмодзи, поэтому рамка не «поедет».
        print("║ " + tu.pad_right(tu.truncate(line, inner), inner) + " ║")
    print("╚" + "═" * (width - 2) + "╝")
    print(RESET)


def slow_print(text: str, delay: float = 0.012) -> None:
    """Print text with a slight typewriter effect (skipped when not a TTY)."""
    if not sys.stdout.isatty():
        print(text)
        return
    for ch in text:
        sys.stdout.write(ch)
        sys.stdout.flush()
        time.sleep(delay)
    print()


def wrap(text: str, width: int | None = None, *, indent: str = "") -> str:
    """Перенос по словам под ширину окна (не шире 100 колонок)."""
    return tu.wrap(text, width or term_width(), indent=indent)


def pause(message: str = "Нажми Enter, чтобы продолжить...") -> None:
    try:
        input(f"\n{DIM}{message}{RESET}")
    except EOFError:
        pass


def ask(prompt: str) -> str:
    """Читает строку. Прерывания пробрасываются как EOFError.

    Так игра корректно завершается, если ввод закончился (pipe/EOF)
    или игрок нажал Ctrl+C.
    """
    try:
        return input(prompt)
    except KeyboardInterrupt:
        print()
        raise EOFError from None


def menu(title: str, options: list[str], *, allow_back: bool = False) -> int:
    """Show a numbered menu and return the selected index (0-based)."""
    width = term_width()
    print(f"\n{BOLD}{tu.wrap(title, width)}{RESET}")
    for i, opt in enumerate(options, start=1):
        _print_option(i, opt, width)
    if allow_back:
        _print_option(0, "Назад", width)

    while True:
        raw = ask(f"{YELLOW}> {RESET}").strip().lower()
        if allow_back and raw == "0":
            return -1
        if raw.isdigit():
            choice = int(raw)
            if 1 <= choice <= len(options):
                return choice - 1
        print(f"{RED}{wrap(f'Некорректный выбор. Введи число от 1 до {len(options)}.')}{RESET}")


def confirm(prompt: str, default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        raw = ask(f"{prompt} {suffix} ").strip().lower()
        if not raw:
            return default
        if raw in ("y", "yes", "д", "да"):
            return True
        if raw in ("n", "no", "н", "нет"):
            return False
        print(f"{RED}{wrap(chr(79) + 'тветь «да» или «нет».')}{RESET}")


def _print_option(index: int, text: str, width: int, *, color: str = "") -> None:
    """Пункт меню с переносом и висячим отступом (не рвёт границы окна)."""
    prefix = f"  {CYAN}{index}.{RESET} "
    prefix_plain = f"  {index}. "
    available = max(8, width - tu.display_width(prefix_plain))
    parts = tu.wrap_display(text, available)
    body = color + parts[0] + RESET if color else parts[0]
    print(prefix + body)
    for part in parts[1:]:
        body = color + part + RESET if color else part
        print(" " * tu.display_width(prefix_plain) + body)


def show_player_panel(player: PlayerState, compact: bool = False) -> None:
    """Панель героя.

    compact=True — короткая версия для низких окон: только строка статов
    и количество предметов, без описаний инвентаря.
    """
    from game.story import MAX_STEPS

    p = player
    width = term_width()
    bar = "═" * width
    thin = "─" * width
    hp_color = GREEN if p.hp > p.max_hp // 2 else (YELLOW if p.hp > 1 else BRIGHT_RED)

    def stat_lines() -> list[str]:
        full = (
            f"HP: {p.hp}/{p.max_hp}   Мана: {p.mana}/{p.max_mana}   "
            f"Удача: {p.luck}   Шаг: {p.current_step}/{MAX_STEPS}"
        )
        half = f"HP: {p.hp}/{p.max_hp}   Мана: {p.mana}/{p.max_mana}"
        if tu.display_width("   " + full) <= width:
            return [
                f"   {hp_color}HP: {p.hp}/{p.max_hp}{RESET}   "
                f"{BLUE}Мана: {p.mana}/{p.max_mana}{RESET}   "
                f"{BRIGHT_YELLOW}Удача: {p.luck}{RESET}   "
                f"{DIM}Шаг: {p.current_step}/{MAX_STEPS}{RESET}"
            ]
        if tu.display_width("   " + half) <= width:
            lines = [
                f"   {hp_color}HP: {p.hp}/{p.max_hp}{RESET}   "
                f"{BLUE}Мана: {p.mana}/{p.max_mana}{RESET}"
            ]
            if tu.display_width(f"   Удача: {p.luck}   Шаг: {p.current_step}/{MAX_STEPS}") <= width:
                lines.append(
                    f"   {BRIGHT_YELLOW}Удача: {p.luck}{RESET}   "
                    f"{DIM}Шаг: {p.current_step}/{MAX_STEPS}{RESET}"
                )
            else:
                lines.append(f"   {BRIGHT_YELLOW}Удача: {p.luck}{RESET}")
                lines.append(f"   {DIM}Шаг: {p.current_step}/{MAX_STEPS}{RESET}")
            return lines
        return [
            f"   {hp_color}HP: {p.hp}/{p.max_hp}{RESET}",
            f"   {BLUE}Мана: {p.mana}/{p.max_mana}{RESET}",
            f"   {BRIGHT_YELLOW}Удача: {p.luck}{RESET}",
            f"   {DIM}Шаг: {p.current_step}/{MAX_STEPS}{RESET}",
        ]

    mods = (
        f"мод. {_fmt_mod(p.modifier('hp'))} / "
        f"{_fmt_mod(p.modifier('mana'))} / "
        f"{_fmt_mod(p.modifier('luck'))}"
    )

    if compact:
        # Компактная панель для низких окон: имя, статы, модификаторы,
        # число предметов. Описания инвентаря — в отдельном пункте меню.
        print(f"{BOLD}{bar}{RESET}")
        name_line = f"👤 {p.name} — {p.character.name}"
        if tu.display_width(name_line) <= width:
            print(f"{BOLD}👤 {p.name}{RESET} {DIM}— {p.character.name}{RESET}")
        else:
            print(f"{BOLD}{wrap('👤 ' + p.name, width)}{RESET}")
            print(f"{DIM}{wrap(p.character.name, width, indent='   ')}{RESET}")
        for line in stat_lines():
            print(line)
        count = len(p.inventory)
        items_hint = f"🎒 предметов: {count}" if count else "🎒 пусто"
        line = f"{mods}   {items_hint}"
        if tu.display_width(line) <= width:
            print(f"{DIM}{line}{RESET}")
        else:
            # Очень узкое окно — по одной строке, каждая с переносом.
            print(f"{DIM}{wrap(mods, width)}{RESET}")
            print(f"{DIM}{wrap(items_hint, width)}{RESET}")
        print(f"{BOLD}{bar}{RESET}")
        return

    print(f"\n{BOLD}{bar}{RESET}")
    # Имя и класс — с переносом, если не влезают в одну строку.
    tail = f" — {MAGENTA}{p.character.name}{RESET}"
    tail_plain = f" — {p.character.name}"
    name_part = f"{BOLD}👤 {p.name}{RESET}"
    if tu.display_width(f"👤 {p.name}{tail_plain}") <= width:
        print(f"{name_part}{tail}")
    elif tu.display_width(f"👤 {p.name}") <= width:
        print(name_part)
        print(f"   {MAGENTA}{p.character.name}{RESET}")
    else:
        print(f"{BOLD}{wrap('👤 ' + p.name, width)}{RESET}")
        print(f"   {MAGENTA}{p.character.name}{RESET}")
    print(f"{DIM}{wrap(p.character.tagline, width - 3, indent='   ')}{RESET}".rstrip())

    for line in stat_lines():
        print(line)
    print(f"{DIM}{wrap('Автомодификаторы: ' + mods, width, indent='   ')}{RESET}")
    print(f"{BOLD}{thin}{RESET}")
    print(f"{BOLD}🎒 Инвентарь:{RESET}")
    if not p.inventory:
        print("   (пусто)")
    else:
        for i, item in enumerate(p.inventory, start=1):
            for line in tu.hanging(f"{i}. {item.name}", item.description, width, indent=3):
                print(f"{line.rstrip()}")
    print(f"{BOLD}{bar}{RESET}")


def _fmt_mod(value: int) -> str:
    return f"+{value}" if value >= 0 else str(value)


def show_achievement(title: str, description: str) -> None:
    width = term_width()
    head = tu.wrap(f"🏆 АЧИВКА РАЗБЛОКИРОВАНА: {title}", width)
    print(f"\n{BRIGHT_YELLOW}{BOLD}{head}{RESET}")
    print(f"{YELLOW}{tu.wrap(description, width - 3, indent='   ')}{RESET}")


def show_ending(player: PlayerState, ending_title: str, ending_text: str) -> None:
    """Экран финала целиком влезает в окно: сначала текст, потом итоги.

    Если места мало, текст аккуратно обрезается с «…», чтобы итоговая
    строка и статистика никогда не уезжали за нижний край.
    """
    from game.story import MAX_STEPS

    width = term_width()
    bar = "═" * width
    head = [
        f"{BOLD}{BRIGHT_YELLOW}{bar}{RESET}",
        f"{BOLD}{BRIGHT_YELLOW}{wrap('ФИНАЛ: ' + ending_title, width)}{RESET}",
        f"{BOLD}{BRIGHT_YELLOW}{bar}{RESET}",
    ]
    status = f"{GREEN}ВЫЖИЛ{RESET}" if player.is_alive else f"{BRIGHT_RED}ПОГИБ{RESET}"
    tail = [
        "",
        f"Итог: {status}",
        wrap(
            f"HP: {player.hp}/{player.max_hp} | Мана: {player.mana}/{player.max_mana} "
            f"| Удача: {player.luck}"
        ),
        wrap(f"Шагов пройдено: {min(player.current_step, MAX_STEPS)}/{MAX_STEPS}"),
        wrap(f"Предметов использовано: {player.items_used}"),
    ]
    budget = max(6, screen_lines() - len(head) - len(tail) - 2)
    lines = wrap(ending_text).splitlines()
    if len(lines) > budget:
        lines = lines[: max(1, budget - 1)] + ["…"]

    for line in head:
        print(line)
    print()
    print("\n".join(lines))
    for line in tail:
        print(line)


def show_intro_lore() -> None:
    text = (
        "Деревня Сырославль жила спокойно, пока однажды ночью луна не пропала. "
        "Не сама луна, конечно — а её отражение в священном Лунном Сыре, который "
        "хранился в храме. Без сыра деревня теряет удачу, коровы дают кефир наоборот, "
        "а по ночам слышится злобное грибное хихиканье.\n\n"
        "Староста говорит, что виноват Грибной Король из подземелий. "
        "Герой (то есть ты) должен спуститься вниз, раскрыть тайну отражения и "
        "вернуть Лунный Сыр. Впереди до 100 шагов и личная история героя.\n\n"
        "Звучит как план. Плохой план. Но план."
    )
    print(f"{CYAN}{wrap(text)}{RESET}")


def print_stat_change(hp_delta: int = 0, mana_delta: int = 0, luck_delta: int = 0) -> None:
    parts: list[str] = []
    if hp_delta:
        color = GREEN if hp_delta > 0 else RED
        sign = "+" if hp_delta > 0 else ""
        parts.append(f"{color}HP {sign}{hp_delta}{RESET}")
    if mana_delta:
        color = BLUE if mana_delta > 0 else RED
        sign = "+" if mana_delta > 0 else ""
        parts.append(f"{color}Мана {sign}{mana_delta}{RESET}")
    if luck_delta:
        color = BRIGHT_YELLOW if luck_delta > 0 else RED
        sign = "+" if luck_delta > 0 else ""
        parts.append(f"{color}Удача {sign}{luck_delta}{RESET}")
    if parts:
        print("  " + "  ".join(parts))


def list_achievements_block(unlocked: Iterable[dict]) -> None:
    unlocked = list(unlocked)
    print(f"\n{BOLD}🏆 Ачивки ({len(unlocked)}):{RESET}")
    if not unlocked:
        print("  Пока нет. Но всё впереди (или нет).")
        return
    for a in unlocked:
        for line in tu.hanging(f"• {a['title']}", a['description'], term_width(), indent=2):
            print(f"  {BRIGHT_YELLOW}{line.strip()}{RESET}"
                  if line.strip().startswith("•") else f"      {line.strip()}")
