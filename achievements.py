"""Achievement definitions and unlock logic."""

from __future__ import annotations

from dataclasses import dataclass

from game.models import PlayerState


@dataclass(frozen=True)
class AchievementDef:
    code: str
    title: str
    description: str


ACHIEVEMENTS: dict[str, AchievementDef] = {
    "first_step": AchievementDef(
        code="first_step",
        title="Первый шаг",
        description="Сделать первый выбор в приключении.",
    ),
    "jackpot": AchievementDef(
        code="jackpot",
        title="Джекпот!",
        description="Выбить критический успех на d21.",
    ),
    "painful_lesson": AchievementDef(
        code="painful_lesson",
        title="Это было больно",
        description="Пережить критический провал и не сдаться.",
    ),
    "lucky_streak": AchievementDef(
        code="lucky_streak",
        title="Везунчик",
        description="Получить 3 успешных броска подряд.",
    ),
    "hoarder": AchievementDef(
        code="hoarder",
        title="Хомяк",
        description="Использовать 3 предмета за одну партию.",
    ),
    "on_the_edge": AchievementDef(
        code="on_the_edge",
        title="На волоске",
        description="Завершить игру живым с 1 HP.",
    ),
    "mushroom_slayer": AchievementDef(
        code="mushroom_slayer",
        title="Грибной король повержен",
        description="Победить Грибного Короля и спасти лунный сыр.",
    ),
    "storyteller": AchievementDef(
        code="storyteller",
        title="Сказочник",
        description="Дойти до любого финала.",
    ),
    "rooster_legend": AchievementDef(
        code="rooster_legend",
        title="Кукареку-легенда",
        description="Пройти игру за Петуха.",
    ),
    "grandma_power": AchievementDef(
        code="grandma_power",
        title="Бабуля не шутит",
        description="Пройти игру за Бабушку.",
    ),
}


# Дополнительные цели завязаны на реально отслеживаемые события партии.
for code, title, description in (
    ("easter_collector", "Охотник за звёздами", "Найти все четыре спрятанные пасхалки."),
    ("steps_5", "На разведке", "Дойти до 5-го шага."),
    ("steps_10", "Тропа начинается", "Дойти до 10-го шага."),
    ("steps_25", "Четверть пути", "Дойти до 25-го шага."),
    ("steps_50", "Полпути", "Дойти до 50-го шага."),
    ("steps_75", "Почти легенда", "Дойти до 75-го шага."),
    ("steps_100", "Сто шагов", "Дойти до 100-го шага."),
    ("personal_1", "Личное дело", "Принять первое личное решение."),
    ("personal_5", "Переплетённые судьбы", "Принять 5 личных решений."),
    ("personal_10", "Своя история", "Принять все 10 личных решений."),
    ("together_5", "Сила дружбы", "Пять раз выбрать помощь союзника в личной истории."),
    ("alone_5", "Самостоятельный герой", "Пять раз выбрать собственный путь в личной истории."),
    ("rolls_10", "Бросок за броском", "Совершить 10 бросков d21."),
    ("rolls_25", "Любимец кубика", "Совершить 25 бросков d21."),
    ("items_1", "Карманная находка", "Использовать предмет."),
    ("victory", "Легенда Сырославля", "Победно завершить приключение."),
    ("hard_victory", "Трудный путь", "Победить на сложном уровне."),
    ("extreme_victory", "Пельмень из стали", "Победить на супер сложном уровне."),
    ("mean_girl_victory", "Характер с перцем", "Победить за Вредную деваху."),
    ("forest_boy_victory", "Голос леса", "Победить за Мальчика из леса."),
    ("werewolf_victory", "Лунный защитник", "Победить за Бервольфа."),
    ("three_bros_victory", "Тройная сила", "Победить за Трёх качков."),
):
    ACHIEVEMENTS[code] = AchievementDef(code, title, description)


def _unlock_matching(player: PlayerState, codes: list[str]) -> list[AchievementDef]:
    return [a for code in codes if (a := unlock(player, code)) is not None]


def check_personal(player: PlayerState) -> list[AchievementDef]:
    choices = [player.flags.get(f"personal_branch_{i}") for i in range(10)]
    count = sum(c in ("together", "alone") for c in choices)
    codes = [f"personal_{n}" for n in (1, 5, 10) if count >= n]
    if choices.count("together") >= 5:
        codes.append("together_5")
    if choices.count("alone") >= 5:
        codes.append("alone_5")
    return _unlock_matching(player, codes)


def all_achievements() -> list[AchievementDef]:
    return list(ACHIEVEMENTS.values())


def get_achievement(code: str) -> AchievementDef:
    return ACHIEVEMENTS[code]


def has_achievement(player: PlayerState, code: str) -> bool:
    return code in player.achievements


def unlock(player: PlayerState, code: str) -> AchievementDef | None:
    """Mark achievement as unlocked in player state.

    Returns the AchievementDef if it was newly unlocked, else None.
    The engine is responsible for persisting it to the DB.
    """
    if code not in ACHIEVEMENTS:
        return None
    if code in player.achievements:
        return None
    player.achievements.add(code)
    return ACHIEVEMENTS[code]


def check_after_roll(player: PlayerState, outcome: str) -> list[AchievementDef]:
    """Check roll-related achievements. Returns newly unlocked ones."""
    unlocked: list[AchievementDef] = []

    if outcome == "crit_success":
        ach = unlock(player, "jackpot")
        if ach:
            unlocked.append(ach)

    if outcome == "crit_fail" and player.is_alive:
        ach = unlock(player, "painful_lesson")
        if ach:
            unlocked.append(ach)

    # Lucky streak: last 3 rolls are successes.
    # We track success/fail as 'S'/'F' in flags.
    streak = player.flags.get("success_streak", 0)
    if streak >= 3:
        ach = unlock(player, "lucky_streak")
        if ach:
            unlocked.append(ach)

    unlocked.extend(_unlock_matching(player, [f"rolls_{n}" for n in (10, 25) if len(player.rolls_history) >= n]))
    return unlocked


def check_after_item_use(player: PlayerState) -> list[AchievementDef]:
    unlocked: list[AchievementDef] = []
    if player.items_used >= 1:
        unlocked.extend(_unlock_matching(player, ["items_1"]))
    if player.items_used >= 3:
        ach = unlock(player, "hoarder")
        if ach:
            unlocked.append(ach)
    return unlocked


def check_after_step(player: PlayerState, step: int) -> list[AchievementDef]:
    unlocked: list[AchievementDef] = []
    unlocked.extend(_unlock_matching(player, [f"steps_{n}" for n in (5, 10, 25, 50, 75, 100) if step >= n]))
    if step >= 1:
        ach = unlock(player, "first_step")
        if ach:
            unlocked.append(ach)
    return unlocked


def check_on_finish(player: PlayerState, victory: bool = False) -> list[AchievementDef]:
    unlocked: list[AchievementDef] = []
    ach = unlock(player, "storyteller")
    if ach:
        unlocked.append(ach)

    if player.is_alive and player.hp == 1:
        ach = unlock(player, "on_the_edge")
        if ach:
            unlocked.append(ach)

    if player.flags.get("mushroom_king_defeated"):
        ach = unlock(player, "mushroom_slayer")
        if ach:
            unlocked.append(ach)

    if victory:
        codes = ["victory", f"{player.character.id}_victory"]
        difficulty = player.flags.get("difficulty")
        if difficulty == "hard":
            codes.append("hard_victory")
        elif difficulty == "extreme":
            codes.append("extreme_victory")
        unlocked.extend(_unlock_matching(player, codes))

    if victory and player.character.id == "rooster":
        ach = unlock(player, "rooster_legend")
        if ach:
            unlocked.append(ach)

    if victory and player.character.id == "grandma":
        ach = unlock(player, "grandma_power")
        if ach:
            unlocked.append(ach)

    return unlocked
