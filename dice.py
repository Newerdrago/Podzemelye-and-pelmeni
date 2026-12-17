"""D21 dice with casino-slot animation and automatic modifiers."""

from __future__ import annotations

import random
import sys
import unicodedata

from game import textutil as tu
from game import theme as theme_mod
import time
from dataclasses import dataclass


# Outcome tiers based on the final (raw + modifier) total.
# The spec defines d21 ranges; we preserve the same thresholds on the total.
OUTCOME_CRIT_FAIL = "crit_fail"
OUTCOME_FAIL = "fail"
OUTCOME_SUCCESS = "success"
OUTCOME_GOOD_SUCCESS = "good_success"
OUTCOME_CRIT_SUCCESS = "crit_success"

OUTCOME_LABELS = {
    OUTCOME_CRIT_FAIL: "КРИТИЧЕСКИЙ ПРОВАЛ",
    OUTCOME_FAIL: "ПРОВАЛ",
    OUTCOME_SUCCESS: "В притык повезло",
    OUTCOME_GOOD_SUCCESS: "УСПЕХ",
    OUTCOME_CRIT_SUCCESS: "КРИТИЧЕСКИЙ УСПЕХ",
}

# Цвета исходов и оформления приходят из активной темы (game/theme.py).
_PALETTE = theme_mod.PALETTES[theme_mod.current_theme()]
OUTCOME_COLORS = dict(_PALETTE["outcomes"])

STAT_LABELS = {
    "hp": "HP",
    "mana": "МАНА",
    "luck": "УДАЧА",
}

RESET = _PALETTE["dice"]["RESET"]
BOLD = _PALETTE["dice"]["BOLD"]
DIM = _PALETTE["dice"]["DIM"]
MAGENTA = _PALETTE["dice"]["MAGENTA"]
CYAN = _PALETTE["dice"]["CYAN"]
YELLOW = _PALETTE["dice"]["YELLOW"]


@dataclass
class RollResult:
    raw: int
    modifier: int
    stat_name: str
    total: int
    outcome: str

    @property
    def label(self) -> str:
        return OUTCOME_LABELS[self.outcome]

    @property
    def color(self) -> str:
        return OUTCOME_COLORS[self.outcome]

    def is_crit_fail(self) -> bool:
        return self.outcome == OUTCOME_CRIT_FAIL

    def is_fail(self) -> bool:
        return self.outcome in (OUTCOME_CRIT_FAIL, OUTCOME_FAIL)

    def is_success(self) -> bool:
        return self.outcome in (OUTCOME_SUCCESS, OUTCOME_GOOD_SUCCESS, OUTCOME_CRIT_SUCCESS)

    def is_crit_success(self) -> bool:
        return self.outcome == OUTCOME_CRIT_SUCCESS


def classify_total(total: int) -> str:
    """Map total to outcome tier using the spec's d21 ranges."""
    if total <= 2:
        return OUTCOME_CRIT_FAIL
    if total <= 5:
        return OUTCOME_FAIL
    if total <= 16:
        return OUTCOME_SUCCESS
    if total <= 19:
        return OUTCOME_GOOD_SUCCESS
    return OUTCOME_CRIT_SUCCESS


def _supports_animation() -> bool:
    return sys.stdout.isatty()


def _dwidth(text: str) -> int:
    """Ширина строки в терминале (эмодзи и широкие символы = 2 столбца)."""
    width = 0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 2
        else:
            width += 1
    return width


def _center(text: str, width: int) -> str:
    pad = max(0, width - _dwidth(text))
    left = pad // 2
    return " " * left + text + " " * (pad - left)


def _fit(text: str, width: int) -> str:
    pad = max(0, width - _dwidth(text))
    return text + " " * pad


# Внутренняя ширина слота по умолчанию (три барабана + отступы).
SLOT_WIDTH_DEFAULT = 38


def _slot_width() -> int:
    """Ширина слота: гарантированно вписывается в окно.

    Внутренняя ширина = ширина окна минус две рамки, но не больше 38
    и не меньше 19 (три барабана по 7 колонок).
    """
    return max(19, min(SLOT_WIDTH_DEFAULT, tu.screen_width() - 2))


def _slot_frame(n1: str, n2: str, n3: str, title: str = "КАЗИНО D21") -> str:
    """Казино-слот с барабанами, гарантированно вписанный в любое окно.

    Три варианта раскладки под ширину терминала: три широких барабана,
    три узких или один (когда окно совсем маленькое).
    """
    width = _slot_width()

    wide_cell, wide_nums = (
        "┌───────┐ ┌───────┐ ┌───────┐",
        "│ {a:^5} │ │ {b:^5} │ │ {c:^5} │",
    )
    narrow_cell, narrow_nums = (
        "┌─────┐ ┌─────┐ ┌─────┐",
        "│ {a:^3} │ │ {b:^3} │ │ {c:^3} │",
    )
    single_cell, single_nums = "┌───────┐", "│ {a:^5} │"

    opts = [
        (wide_cell, wide_nums.format(a=n1, b=n2, c=n3)),
        (narrow_cell, narrow_nums.format(a=n1, b=n2, c=n3)),
        (single_cell, single_nums.format(a=n1)),
    ]
    cell, nums = opts[-1]
    for candidate_cell, candidate_nums in opts:
        if tu.display_width(candidate_cell) <= width:
            cell, nums = candidate_cell, candidate_nums
            break

    def fit(text: str) -> str:
        return tu.pad_right(tu.truncate(text, width), width)

    nums_colored = fit(nums)
    for value in (n1, n2, n3):
        nums_colored = nums_colored.replace(
            f" {value} ",
            f" {CYAN}{BOLD}{value}{RESET} ",
            1,
        )

    bottom = cell.translate(str.maketrans("┌┐", "└┘"))

    title_text = f"🎰  {title}  🎰"
    if tu.display_width(title_text) > width:
        title_text = title
    title_text = tu.truncate(title_text, width)

    border = "═" * width
    return (
        f"{MAGENTA}{BOLD}╔{border}╗{RESET}\n"
        f"{MAGENTA}{BOLD}║{RESET}{tu.center(title_text, width)}{MAGENTA}{BOLD}║{RESET}\n"
        f"{MAGENTA}{BOLD}╠{border}╣{RESET}\n"
        f"{MAGENTA}{BOLD}║{RESET}{fit(cell)}{MAGENTA}{BOLD}║{RESET}\n"
        f"{MAGENTA}{BOLD}║{RESET}{nums_colored}{MAGENTA}{BOLD}║{RESET}\n"
        f"{MAGENTA}{BOLD}║{RESET}{fit(bottom)}{MAGENTA}{BOLD}║{RESET}\n"
        f"{MAGENTA}{BOLD}╚{border}╝{RESET}"
    )


def _compact_slot(raw: int) -> str:
    """Однострочный слот для невысоких окон: 🎰 [ 7 | 7 | 7 ]."""
    return (
        f"{MAGENTA}{BOLD}🎰 [{RESET} "
        f"{CYAN}{BOLD}{raw:>2}{RESET} {MAGENTA}|{RESET} "
        f"{CYAN}{BOLD}{raw:>2}{RESET} {MAGENTA}|{RESET} "
        f"{CYAN}{BOLD}{raw:>2}{RESET} {MAGENTA}]{RESET}"
    )


def _render_frame(frame: str, lines_count: int) -> None:
    # Move cursor up to overwrite previous frame.
    sys.stdout.write(f"\033[{lines_count}A\r")
    sys.stdout.write(frame + "\n")
    sys.stdout.flush()


def _print_static_roll(raw: int) -> None:
    frame = _slot_frame(str(raw), str(raw), str(raw))
    print(frame)


def roll_d21(
    *,
    modifier: int = 0,
    stat_name: str = "удача",
    reason: str = "",
    animate: bool = True,
    compact: bool | None = None,
) -> RollResult:
    """Roll a d21 with a casino-slot animation and an automatic modifier.

    The raw die is 1..21. The modifier is applied automatically (from stats).
    The outcome is determined by the total.
    """
    raw = random.randint(1, 21)
    total = raw + modifier
    outcome = classify_total(total)
    result = RollResult(
        raw=raw,
        modifier=modifier,
        stat_name=stat_name,
        total=total,
        outcome=outcome,
    )

    # В невысоком окне рисуем компактный вариант: иначе экран прокрутится
    # и вид «съедет» вниз после выбора действия.
    if compact is None:
        compact = tu.screen_height() < 34

    if reason:
        prefix = "🎲 Проверка: "
        width = max(10, tu.screen_width() - tu.display_width(prefix))
        print(f"{BOLD}{prefix}{RESET}{tu.wrap(reason, width)}")

    stat_label = STAT_LABELS.get(stat_name.lower(), stat_name.upper())
    mod_sign = f"+{modifier}" if modifier >= 0 else str(modifier)

    if compact:
        print(
            f"{DIM}"
            + tu.wrap(f"мод. {stat_label} {mod_sign}") + f"{RESET}"
        )
    else:
        print(
            f"{DIM}"
            + tu.wrap(
                f"Автоматический модификатор: {stat_label} {mod_sign} "
                f"(применяется к броску d21)"
            )
            + f"{RESET}"
        )

    can_animate = animate and _supports_animation() and not compact

    if compact:
        # В телефоне крутим одну строку, не сдвигая остальной экран.
        if animate and _supports_animation():
            for frame_index in range(14):
                displayed = random.randint(1, 21)
                sys.stdout.write("\r\033[2K" + _compact_slot(displayed))
                sys.stdout.flush()
                time.sleep(0.045 + frame_index * 0.004)
            sys.stdout.write("\r\033[2K")
        print(_compact_slot(raw), flush=True)
    elif not can_animate:
        # Simple dramatic pause without cursor tricks.
        print(f"{DIM}Крутим барабан...{RESET}")
        time.sleep(0.4)
        _print_static_roll(raw)
    else:
        # Slot animation: spin random numbers, then lock reels one by one.
        reels = [random.randint(1, 21), random.randint(1, 21), random.randint(1, 21)]
        locks = [False, False, False]
        frame = _slot_frame("?", "?", "?")
        lines_count = frame.count("\n") + 1
        # Print initial frame.
        print(frame)

        # Phase 1: all spinning.
        for _ in range(14):
            for i in range(3):
                if not locks[i]:
                    reels[i] = random.randint(1, 21)
            _render_frame(
                _slot_frame(str(reels[0]), str(reels[1]), str(reels[2])),
                lines_count,
            )
            time.sleep(0.06)

        # Lock first reel to raw.
        locks[0] = True
        reels[0] = raw
        for _ in range(8):
            for i in range(3):
                if not locks[i]:
                    reels[i] = random.randint(1, 21)
            _render_frame(
                _slot_frame(str(reels[0]), str(reels[1]), str(reels[2])),
                lines_count,
            )
            time.sleep(0.08)

        # Lock second.
        locks[1] = True
        reels[1] = raw
        for _ in range(8):
            for i in range(3):
                if not locks[i]:
                    reels[i] = random.randint(1, 21)
            _render_frame(
                _slot_frame(str(reels[0]), str(reels[1]), str(reels[2])),
                lines_count,
            )
            time.sleep(0.1)

        # Lock third (final).
        locks[2] = True
        reels[2] = raw
        _render_frame(
            _slot_frame(str(reels[0]), str(reels[1]), str(reels[2])),
            lines_count,
        )
        time.sleep(0.2)

    # Result breakdown.
    print()
    width = tu.screen_width()
    result_line = (
        f"d21 = {raw}  |  модификатор ({stat_label}) = {mod_sign}  |  ИТОГО = {total}"
    )
    if not compact and tu.display_width(f"Результат броска: {result_line}") <= width:
        print(
            f"{BOLD}Результат броска:{RESET} "
            f"{result_line.replace(str(raw), BOLD + str(raw) + RESET, 1)}"
        )
        print(
            f"{BOLD}Исход:{RESET} {result.color}{BOLD}"
            f"{tu.wrap(result.label, max(8, width - 7))}{RESET}"
        )
        _print_tier_hint(raw)
        return result

    if not compact:
        print(f"{BOLD}Результат броска:{RESET}")
        for part in (f"d21 = {raw}", f"модификатор ({stat_label}) = {mod_sign}",
                     f"ИТОГО = {total}"):
            print(f"{tu.wrap('  ' + part, width)}")
        print(
            f"{BOLD}Исход:{RESET} {result.color}{BOLD}"
            f"{tu.wrap(result.label, max(8, width - 7))}{RESET}"
        )
        _print_tier_hint(raw)
        return result

    # Компактно: результат и исход в одну строку, шкала — только если влезает.
    line = f"Результат: d21 {raw} {mod_sign} = {total}"
    # В узком окне (24 колонки) строка не должна вылезать за край.
    if tu.display_width(line) > width:
        line = f"d21 {raw} {mod_sign} = {total}"
        outcome = f"Исход: {result.label}"
        candidate = f"Итог: {line}   ·   {result.label}"
        if tu.display_width(candidate) <= width:
            print(f"{BOLD}Итог:{RESET} d21 {raw} {mod_sign} = {BOLD}{total}{RESET}"
                  f"   ·   {result.color}{BOLD}{result.label}{RESET}")
            _print_tier_hint_compact()
            return result
        print(f"{BOLD}Итог:{RESET} d21 {raw} {mod_sign} = {BOLD}{total}{RESET}")
        print(f"{BOLD}Исход:{RESET} {result.color}{BOLD}{tu.wrap(result.label, width)}{RESET}")
        _print_tier_hint_compact()
        return result
    outcome = f"Исход: {result.label}"
    combined = f"{line}   ·   {outcome}"
    if tu.display_width(combined) <= width:
        print(
            f"{BOLD}Результат:{RESET} d21 {raw} {mod_sign} = {BOLD}{total}{RESET}"
            f"   ·   {result.color}{BOLD}{result.label}{RESET}"
        )
    else:
        print(f"{BOLD}Результат:{RESET} d21 {raw} {mod_sign} = {BOLD}{total}{RESET}")
        print(f"{BOLD}Исход:{RESET} {result.color}{BOLD}{result.label}{RESET}")
    _print_tier_hint_compact()
    return result


def _print_tier_hint_compact() -> None:
    """Короткая шкала: одна строка, если влезает в окно (иначе молчим)."""
    hint = "1-2 крит.провал | 3-5 провал | 6-16 успех | 17-19 хорош. | 20-21 крит.успех"
    if tu.display_width(hint) <= tu.screen_width():
        print(f"{DIM}{hint}{RESET}")


def _print_tier_hint(raw: int) -> None:
    """Show the d21 tier table as a small hint (перенос по ширине окна)."""
    width = tu.screen_width()
    parts = [
        "1-3 крит.провал",
        "4-7 провал",
        "8-13 успех",
        "14-19 хорош.успех",
        "20-21 крит.успех",
    ]
    one_line = f"Шкала d21: {' | '.join(parts)}"
    if tu.display_width(one_line) <= width:
        print(f"{DIM}{one_line}{RESET}")
    else:
        print(f"{DIM}Шкала d21:{RESET}")
        for part in parts:
            print(f"{DIM}  {tu.truncate(part, width - 2)}{RESET}")


def roll_plain_d21() -> int:
    """Roll a raw d21 without animation (used for small internal randomness)."""
    return random.randint(1, 21)
