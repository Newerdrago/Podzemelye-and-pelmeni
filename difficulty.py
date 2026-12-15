"""Уровни сложности: поправка ко всем проверкам d21, не к самому кубику."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Difficulty:
    id: str
    title: str
    roll_modifier: int
    allocation_bonus: int


DIFFICULTIES = (
    Difficulty("easy", "Лёгкий", 3, 5),
    Difficulty("normal", "Средний", 0, 0),
    Difficulty("hard", "Сложный", -3, -3),
    Difficulty("extreme", "Супер сложный", -6, -5),
)
BY_ID = {difficulty.id: difficulty for difficulty in DIFFICULTIES}


def get_difficulty(value: str | None) -> Difficulty:
    """Старые партии без выбора сложности работают как средние."""
    return BY_ID.get(value, BY_ID["normal"])
