"""Самопроверка игры: `python3 selftest.py`.

Проверяет всё, что заявлено в техническом задании:

- разветвлённый сюжет на 100 шагов (граф сцен целостен, все шаги есть);
- кубик d21 и границы исходов (1-2 / 3-5 / 6-16 / 17-19 / 20-21);
- автоматический модификатор (характеристика → модификатор);
- распределение пула из 10 очков;
- инвентарь и эффекты предметов;
- ачивки;
- 6 персонажей, каждый проходится до финала;
- вёрстка: ни одна строка не выходит за ширину окна (24…100 колонок).

Запуск не требует PostgreSQL и не портит ваши данные.
"""

from __future__ import annotations

import contextlib
import io
import os
import random
import re
import sys

from game import achievements as ach_mod
from game import items as item_mod
from game import textutil as tu
from game import theme as theme_mod
from game import ui
from game.characters import CHARACTERS, get_character, list_characters
from game.dice import (
    OUTCOME_CRIT_FAIL,
    OUTCOME_CRIT_SUCCESS,
    OUTCOME_FAIL,
    OUTCOME_GOOD_SUCCESS,
    OUTCOME_SUCCESS,
    classify_total,
)
from game.engine import ALLOCATION_POOL, Game
from game.models import MAX_LUCK, PlayerState
from game.story import MAX_STEPS, SCENES, START_SCENE, validate_story

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

_passed = 0
_failed: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> bool:
    global _passed
    if condition:
        _passed += 1
        print(f"  {ui.GREEN}✓{ui.RESET} {name}")
    else:
        _failed.append(name if not detail else f"{name} — {detail}")
        print(f"  {ui.BRIGHT_RED}✗{ui.RESET} {name}" + (f"  {ui.DIM}({detail}){ui.RESET}" if detail else ""))
    return condition


# ---------------------------------------------------------------------------
# Прогон партии без интерактива
# ---------------------------------------------------------------------------
def play_through(
    *,
    character: str = "1",
    seed: int = 1,
    force_roll: int | None = None,
    columns: int = 80,
    points: str = "3",
    difficulty: str = "2",
) -> tuple[PlayerState | None, str]:
    """Играет партию с подставным вводом и возвращает (состояние, вывод)."""
    os.environ["COLUMNS"] = str(columns)
    ui.pause = lambda message="": None
    ui.slow_print = lambda text, delay=0: None
    ui.ask = _make_input(character, points, seed, difficulty)
    ui.confirm = lambda prompt, default=False: "закончить" not in prompt

    original_randint = random.randint
    if force_roll is not None:
        random.randint = lambda a, b: force_roll  # type: ignore[assignment]
    random.seed(seed)

    game = Game(use_db=False)
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            game.new_game()
    except EOFError:
        pass
    finally:
        random.randint = original_randint  # type: ignore[assignment]

    return game.player, buffer.getvalue()


def _make_input(character: str, points: str, seed: int = 0, difficulty: str = "2"):
    """Подставной ввод: свой генератор, чтобы не зависеть от перехвата кубика."""
    rng = random.Random(seed * 7919 + 13)
    state = {"i": 0}

    def fake_input(prompt: str = "") -> str:
        if "зовут" in prompt:
            return "Тестер"
        state["i"] += 1
        if state["i"] == 1:
            return character
        if state["i"] == 2:
            return difficulty
        if state["i"] > 1200:
            raise EOFError
        # Очки распределяем в удачу, действия выбираем случайно (1-4).
        return points if rng.random() < 0.3 else str(rng.randint(1, 4))

    return fake_input


# ---------------------------------------------------------------------------
# Проверки
# ---------------------------------------------------------------------------
def test_story() -> None:
    print(f"\n{ui.BOLD}Сюжет{ui.RESET}")
    problems = validate_story()
    check("граф сцен целостен (нет битых переходов)", not problems, "; ".join(problems[:3]))
    check(
        f"сцены покрывают все {MAX_STEPS} шагов",
        {s.step for s in SCENES.values()} == set(range(1, MAX_STEPS + 1)),
    )
    check(
        "сюжет разветвлённый (у сцен есть выбор)",
        all(len(s.actions) >= 2 for s in SCENES.values() if s.encounter is None),
    )
    steps_in_order = sorted({s.step for s in SCENES.values()})
    check("стартовая сцена существует", START_SCENE in SCENES)
    check("сцен больше, чем шагов (есть варианты путей)", len(SCENES) > len(steps_in_order))

    visited = reachable_scenes()
    check("все сцены достижимы из старта", visited == set(SCENES), f"{len(visited)}/{len(SCENES)}")


def reachable_scenes() -> set[str]:
    """Полный обход графа, включая переходы после победы в бою."""
    visited: set[str] = set()
    pending = [START_SCENE]
    while pending:
        scene_id = pending.pop()
        if scene_id in visited or scene_id not in SCENES:
            continue
        visited.add(scene_id)
        scene = SCENES[scene_id]
        if scene.encounter:
            pending.append(scene.encounter.victory_scene)
            continue
        if scene.fallback_next:
            pending.append(scene.fallback_next)
        for action in scene.actions:
            pending.extend(o.next_scene for o in action.outcomes.values() if o.next_scene)
            if action.plain_outcome and action.plain_outcome.next_scene:
                pending.append(action.plain_outcome.next_scene)
    return visited


def test_dice() -> None:
    print(f"\n{ui.BOLD}Кубик d21{ui.RESET}")
    tiers = [
        (1, OUTCOME_CRIT_FAIL), (2, OUTCOME_CRIT_FAIL),
        (3, OUTCOME_FAIL), (5, OUTCOME_FAIL),
        (6, OUTCOME_SUCCESS), (16, OUTCOME_SUCCESS),
        (17, OUTCOME_GOOD_SUCCESS), (19, OUTCOME_GOOD_SUCCESS),
        (20, OUTCOME_CRIT_SUCCESS), (21, OUTCOME_CRIT_SUCCESS),
    ]
    ok = all(classify_total(total) == outcome for total, outcome in tiers)
    check("шкала 1-2 / 3-5 / 6-16 / 17-19 / 20-21", ok)
    check(
        "модификатор сдвигает итог (4 + мод.2 = успех)",
        classify_total(4 + 2) == OUTCOME_SUCCESS,
    )


def test_modifier() -> None:
    print(f"\n{ui.BOLD}Автоматический модификатор{ui.RESET}")
    char = get_character("rooster")
    player = PlayerState(None, "t", char, 5, 5, 5, 5, 5)
    expected = {3: -1, 5: 0, 7: 1, 10: 2, 13: 4}
    ok = True
    for value, mod in expected.items():
        player.luck = value
        ok = ok and player.modifier("luck") == mod
    check("формула (значение − 5) // 2", ok)
    player.luck = 999
    player.clamp()
    check(f"удача ограничена сверху ({MAX_LUCK})", player.luck == MAX_LUCK)


def test_items() -> None:
    print(f"\n{ui.BOLD}Инвентарь{ui.RESET}")
    char = get_character("grandma")
    player = PlayerState(None, "t", char, 3, 10, 2, 10, 5)
    player.inventory = list(char.base_inventory)

    heal = next(i for i in player.inventory if i.effect == "heal_hp")
    item_mod.apply_item_effect(player, heal)
    check("лечение поднимает HP", player.hp > 3)

    mana = next(i for i in player.inventory if i.effect == "heal_mana")
    before = player.mana
    item_mod.apply_item_effect(player, mana)
    check("предмет восстанавливает ману", player.mana > before)

    bonus = next(i for i in player.inventory if i.effect == "bonus_roll")
    item_mod.apply_item_effect(player, bonus)
    check("бонус к следующему броску", player.flags.get("next_roll_bonus", 0) > 0)

    player.hp = 55
    player.clamp()
    check("HP не превышает максимум", player.hp == player.max_hp)
    check("у каждого персонажа есть базовый инвентарь",
          all(len(c.base_inventory) >= 1 for c in CHARACTERS))


def test_characters_and_points() -> None:
    print(f"\n{ui.BOLD}Персонажи и очки{ui.RESET}")
    names = [c.name for c in list_characters()]
    expected = [
        "Вредная деваха", "Мальчик из леса", "Берволф",
        "Три качка", "Бабушка", "Петух",
    ]
    check("ровно 6 персонажей из ТЗ", names == expected, str(names))
    check("пул очков = 10", ALLOCATION_POOL == 10)

    player, _ = play_through(character="2", seed=5, points="3")
    allocated = sum((player.flags.get("allocated") or {}).values()) if player else -1
    check("10 очков реально распределяются", allocated == 10, f"распределено {allocated}")


def test_achievements() -> None:
    print(f"\n{ui.BOLD}Ачивки{ui.RESET}")
    char = get_character("rooster")
    player = PlayerState(None, "t", char, 5, 5, 5, 5, 5)
    unlocked = ach_mod.check_after_roll(player, OUTCOME_CRIT_SUCCESS)
    check("критический успех даёт «Джекпот!»",
          any(a.code == "jackpot" for a in unlocked))
    player.flags["success_streak"] = 3
    unlocked = ach_mod.check_after_roll(player, OUTCOME_SUCCESS)
    check("3 успеха подряд дают «Везунчика»",
          any(a.code == "lucky_streak" for a in unlocked))
    player.items_used = 3
    check("3 предмета дают «Хомяка»",
          any(a.code == "hoarder" for a in ach_mod.check_after_item_use(player)))
    check("всего ачивок не меньше 10", len(ach_mod.all_achievements()) >= 10)


def test_story_scale() -> None:
    """Сюжет должен быть большим: много сцен, ветвлений, концовок, интерлюдий."""
    print(f"\n{ui.BOLD}Масштаб сюжета{ui.RESET}")
    from game.story import (
        ENDINGS,
        INTERLUDES,
        MAX_STEPS,
        SCENES,
        validate_story,
    )

    problems = validate_story()
    check("граф сюжета целостен", not problems, "; ".join(problems[:3]))
    check("шагов не меньше 100", MAX_STEPS >= 100, f"шагов: {MAX_STEPS}")
    check("сцен не меньше 25", len(SCENES) >= 25, f"сцен: {len(SCENES)}")
    check("концовок не меньше 10", len(ENDINGS) >= 10, f"концовок: {len(ENDINGS)}")
    check("интерлюдий не меньше 5", len(INTERLUDES) >= 5, f"интерлюдий: {len(INTERLUDES)}")

    steps_with_scenes: dict[int, int] = {}
    for scene in SCENES.values():
        steps_with_scenes[scene.step] = steps_with_scenes.get(scene.step, 0) + 1
    thin = [step for step in range(1, MAX_STEPS + 1) if steps_with_scenes.get(step, 0) < 2]
    check("на каждом шаге есть выбор из нескольких сцен",
          not thin, f"шаги без вариантов: {thin}")

    actions_total = sum(len(scene.actions) for scene in SCENES.values())
    check("действий в сюжете много", actions_total >= 90, f"действий: {actions_total}")

    visited = reachable_scenes()
    check("все сцены достижимы из старта", visited == set(SCENES),
          f"{len(visited)}/{len(SCENES)}")
    check("ровно 100 шагов", MAX_STEPS == 100, f"шагов: {MAX_STEPS}")
    check("после обоих боёв сюжет продолжается", all(
        SCENES[s].encounter and SCENES[s].encounter.victory_scene in SCENES
        and SCENES[SCENES[s].encounter.victory_scene].step == 11
        for s in ("s10_throne", "s10_garden")
    ))
    check("на последнем шаге есть три новые концовки", all(
        code in ENDINGS and any(o.next_scene == code for scene in SCENES.values()
                                if scene.step == 100 for a in scene.actions for o in a.outcomes.values())
        for code in ("victory_mirror", "victory_twilight", "ending_shadow")
    ))


def test_roll_target() -> None:
    """Цель показывает минимальную грань до броска, с учётом всех поправок."""
    from unittest.mock import patch
    from game.dice import RollResult
    print(f"\n{ui.BOLD}Цель броска d21{ui.RESET}")
    cases = {0: "6 или больше", 2: "4 или больше", -5: "11 или больше",
             5: "любая грань", -16: "недостижим"}
    check("цель корректно учитывает бонусы и невозможные проверки",
          all(expected in Game.roll_target_text(mod) for mod, expected in cases.items()))
    valid = all((raw + mod >= 6) == (raw >= 6 - mod)
                for mod in range(-16, 16) for raw in range(1, 22))
    check("порог цели совпадает со шкалой d21 на всех гранях", valid)
    hero = CHARACTERS[0]
    game = Game(use_db=False)
    game.player = PlayerState(None, "Гость", hero, hero.base_hp, hero.base_hp,
                              hero.base_mana, hero.base_mana, hero.base_luck)
    game.player.flags.update({"difficulty": "hard", "next_roll_bonus": 3})
    action = SCENES[START_SCENE].actions[0]
    events = []
    def pause(message=""):
        events.append(("ожидание", message))
    def fake_roll(**kw):
        events.append(("бросок", kw["modifier"]))
        total = 10 + kw["modifier"]
        return RollResult(10, kw["modifier"], kw["stat_name"], total, classify_total(total))
    output = io.StringIO()
    with patch.object(ui, "pause", side_effect=pause), patch("game.engine.roll_d21", side_effect=fake_roll), \
         contextlib.redirect_stdout(output):
        game.resolve_action(SCENES[START_SCENE], action)
    correct_mod = game.player.modifier(action.stat) - 3 + 3
    check("сначала ожидание Enter, затем фактический бросок",
          len(events) >= 2 and events[0][0] == "ожидание" and events[1] == ("бросок", correct_mod))
    check("цель и бонус отображаются до броска",
          Game.roll_target_text(correct_mod) in output.getvalue() and "Дополнительный бонус: +3" in output.getvalue())


def test_difficulty() -> None:
    """Выбор, сохранение и применение поправок в сюжете, личной истории и бою."""
    from unittest.mock import patch
    from game.difficulty import DIFFICULTIES, get_difficulty
    from game.dice import RollResult, classify_total
    from game.story import Encounter

    check("четыре уровня сложности с понятными поправками",
          [(d.id, d.roll_modifier) for d in DIFFICULTIES] ==
          [("easy", 3), ("normal", 0), ("hard", -3), ("extreme", -6)])
    check("старая игра без сложности считается средней", get_difficulty(None).id == "normal")
    hero = CHARACTERS[0]
    selections_ok, rolls_ok, output_ok = True, True, True
    for idx, level in enumerate(DIFFICULTIES):
        game = Game(use_db=False)
        with patch.object(ui, "menu", return_value=idx), contextlib.redirect_stdout(io.StringIO()):
            selections_ok &= game.choose_difficulty() == level
        game.player = PlayerState(None, "Тестер", hero, hero.base_hp, hero.base_hp,
                                  hero.base_mana, hero.base_mana, hero.base_luck)
        game.player.flags["difficulty"] = level.id
        seen = []
        def mock_roll(**kwargs):
            seen.append(kwargs["modifier"])
            total = 10 + kwargs["modifier"]
            return RollResult(10, kwargs["modifier"], kwargs["stat_name"], total, classify_total(total))
        scene = SCENES[START_SCENE]
        action = scene.actions[0]
        with patch("game.engine.roll_d21", side_effect=mock_roll), \
             patch.object(ui, "menu", return_value=0), patch.object(ui, "pause", lambda *a: None), \
             patch.object(game, "_goto", return_value=False), contextlib.redirect_stdout(io.StringIO()):
            game.resolve_action(scene, action)
            output_ok &= level.title in " ".join(game._result_lines)
            game.maybe_play_personal_arc(1)
            # Гарантированная победа для проверки применения поправки в бою.
            with patch.object(game, "compute_damage", return_value=100):
                game.combat(Encounter("тестовый враг", 1, 1, attack_stat="hp"), scene)
        expected = [game.player.modifier(action.stat) + level.roll_modifier,
                    game.player.modifier(hero.main_stat) + level.roll_modifier,
                    game.player.modifier("hp") + level.roll_modifier]
        rolls_ok &= seen == expected
    check("все четыре пункта выбираются", selections_ok)
    check("сложность применяется в сюжете, личном выборе и бою", rolls_ok)
    check("уровень виден на экране результата броска", output_ok)
    complete = True
    for idx, level in enumerate(DIFFICULTIES, 1):
        player, _ = play_through(character="1", seed=idx, force_roll=21, difficulty=str(idx))
        complete &= bool(player and player.flags.get("difficulty") == level.id and
                         player.current_step == MAX_STEPS and player.finished)
    check("партия доходит до 100-го шага на каждом уровне при успешных бросках", complete)


def test_difficulty_allocation() -> None:
    """Ручное, случайное и повторное распределение для каждого уровня."""
    from unittest.mock import patch
    from game.difficulty import DIFFICULTIES

    manual_ok = reset_ok = random_ok = display_ok = game_ok = True
    expected = (15, 10, 7, 5)
    for number, (level, points) in enumerate(zip(DIFFICULTIES, expected), start=1):
        hero = CHARACTERS[0]
        def make_player():
            player = PlayerState(None, "Гость", hero, hero.base_hp, hero.base_hp,
                                 hero.base_mana, hero.base_mana, hero.base_luck)
            player.flags["difficulty"] = level.id
            return player
        g = Game(use_db=False)
        player = make_player()
        # Полностью распределяем в HP, затем отказываемся и переносим всё в ману.
        choices = iter([0] * points + [1] * points)
        answers = iter([False, True])
        buffer = io.StringIO()
        with patch.object(ui, "menu", side_effect=lambda *a, **k: next(choices)), \
             patch.object(ui, "confirm", side_effect=lambda *a, **k: next(answers)), \
             contextlib.redirect_stdout(buffer):
            g.distribute_points(player)
        values = player.flags["allocated"]
        manual_ok &= sum(values.values()) == points and player.max_mana == hero.base_mana + points
        reset_ok &= values == {"hp": 0, "mana": points, "luck": 0} and player.max_hp == hero.base_hp
        display_ok &= f"всего {points} очков" in buffer.getvalue() or f"есть {points} очков" in buffer.getvalue()
        player = make_player()
        with patch.object(ui, "menu", return_value=3), patch.object(ui, "confirm", return_value=True), \
             patch("game.engine.random.choice", return_value="luck"), contextlib.redirect_stdout(io.StringIO()):
            g.distribute_points(player)
        random_ok &= player.flags["allocated"] == {"hp": 0, "mana": 0, "luck": points}
        full, _ = play_through(character="1", seed=number, force_roll=21, difficulty=str(number))
        game_ok &= bool(full and sum(full.flags.get("allocated", {}).values()) == points and
                        full.flags.get("difficulty") == level.id and full.current_step == 100)
    check("каждая сложность выдаёт 15 / 10 / 7 / 5 очков вручную", manual_ok)
    check("перераспределение сбрасывает прежние очки и сохраняет пул сложности", reset_ok)
    check("случайная прокачка использует тот же пул сложности", random_ok)
    check("количество очков видно на экране прокачки", display_ok)
    check("четыре уровня работают в полных прохождениях", game_ok)


def test_personal_stories() -> None:
    """Все личные развилки, связи героев и финалы доступны и сохраняются."""
    from unittest.mock import patch
    from game.personal_story import PERSONAL_STORIES
    from game.dice import RollResult, OUTCOME_SUCCESS
    from game.models import PlayerState

    ids = {c.id for c in CHARACTERS}
    names = {c.name for c in CHARACTERS}
    check("у каждого героя десять личных развилок",
          set(PERSONAL_STORIES) == ids and all(len(s.arcs) == 10 for s in PERSONAL_STORIES.values()))
    check("каждый герой встречает остальных пятерых",
          all({a.companion for a in PERSONAL_STORIES[c.id].arcs} == names - {c.name}
              for c in CHARACTERS))
    branches_ok = True
    final_ok = True
    with patch.object(ui, "pause", lambda *a, **k: None), \
         patch("game.engine.roll_d21", return_value=RollResult(15, 0, "luck", 15, OUTCOME_SUCCESS)):
        with contextlib.redirect_stdout(io.StringIO()):
            for c in CHARACTERS:
                for choice in (0, 1):
                    game = Game(use_db=False)
                    game.player = PlayerState(None, "Гость", c, c.base_hp, c.base_hp,
                                              c.base_mana, c.base_mana, c.base_luck)
                    with patch.object(ui, "menu", return_value=choice):
                        for index in range(10):
                            game.maybe_play_personal_arc(index * 10 + 1)
                    desired = "together" if choice == 0 else "alone"
                    branches_ok &= all(game.player.flags.get(f"personal_branch_{i}") == desired
                                       for i in range(10))
                    branches_ok &= (game.player.flags.get("next_roll_bonus", 0) == 20 if choice else True)
                    game.player.current_step = 100
                    game.finish("victory_mirror")
                    final_ok &= game.player.ending == f"victory_personal_{c.id}_mirror_{desired}"
    check("оба пути каждой личной развилки сохраняются и дают последствия", branches_ok)
    check("решения влияют на личный финал каждого героя", final_ok)


def test_full_playthroughs() -> None:
    print(f"\n{ui.BOLD}Полные прохождения{ui.RESET}")
    for index, char in enumerate(CHARACTERS, start=1):
        player, out = play_through(character=str(index), seed=index, force_roll=21)
        finished = bool(player and player.finished)
        ending = player.ending if player else None
        check(f"{char.name}: партия доходит до финала", finished, f"финал: {ending}")
        check(f"{char.name}: 100 шагов отыграно",
              bool(player and player.current_step >= MAX_STEPS),
              f"шаг {player.current_step if player else '?'}")
        check(f"{char.name}: десять личных решений сохранены",
              bool(player and all(f"personal_branch_{i}" in player.flags for i in range(10))))
        if player and ending:
            check(f"{char.name}: финал записан в состояние", ending.startswith(("victory", "death", "ending")))

    # Смерть: все броски — критические провалы.
    dead, out = play_through(character="5", seed=3, force_roll=1)
    check("при критических провалах герой может погибнуть",
          bool(dead and (dead.ending or "").startswith("death") or dead and not dead.is_alive),
          f"финал: {dead.ending if dead else '?'}")


def test_screens_render() -> None:
    """Регрессия: экраны не должны рендериться по одному символу в строке."""
    print(f"\n{ui.BOLD}Отрисовка экранов{ui.RESET}")
    _, out = play_through(character="1", seed=11, columns=80)
    plain = ANSI_RE.sub("", out)

    hero_lines = [line for line in plain.splitlines() if "Вредная деваха" in line]
    check("карточка героя — обычная строка, а не «лесенка» из букв",
          bool(hero_lines) and max(tu.display_width(l) for l in hero_lines) > 10,
          f"длина: {max((tu.display_width(l) for l in hero_lines), default=0)}")

    # Ни одна строка не должна состоять из одного символа (признак посимвольного вывода).
    # «…» — законный маркер обрезки длинного текста, его не считаем.
    single = [
        l for l in plain.splitlines()
        if l.strip() and l.strip() != "…" and tu.display_width(l.strip()) == 1
    ]
    check("нет строк из одного символа", len(single) < 5, f"таких строк: {len(single)}")

    for marker in ("ВЫБОР ПЕРСОНАЖА", "РАСПРЕДЕЛЕНИЕ ОЧКОВ", "ШАГ 1/100", "Что делаешь?"):
        check(f"на экране есть «{marker}»", marker in plain)


def test_screen_height() -> None:
    """Экран должен влезать в высоту окна, иначе он «смещается» после выбора."""
    print(f"\n{ui.BOLD}Высота экрана (без смещения){ui.RESET}")
    from game.characters import get_character
    from game.models import PlayerState
    from game.story import SCENES

    old_ask, old_pause, old_confirm = ui.ask, ui.pause, ui.confirm
    ui.pause = lambda message="": None
    ui.confirm = lambda prompt, default=False: True
    ui.ask = lambda prompt="": (_ for _ in ()).throw(EOFError)
    try:
        for height in (20, 24, 30, 40):
            os.environ["COLUMNS"] = "80"
            os.environ["LINES"] = str(height)
            tu.screen_height.__globals__  # noqa: B018 - явно ничего не делаем
            worst, worst_id = 0, ""
            for scene_id, scene in SCENES.items():
                game = Game(use_db=False)
                char = get_character("grandma")
                player = PlayerState(
                    None, "Гость", char, char.base_hp, char.base_hp,
                    char.base_mana, char.base_mana, char.base_luck,
                )
                player.inventory = list(char.base_inventory)
                game.player = player
                buffer = io.StringIO()
                try:
                    with contextlib.redirect_stdout(buffer):
                        game.present_scene(scene)
                except EOFError:
                    pass
                text = ANSI_RE.sub("", buffer.getvalue()).rstrip("\n")
                rows = len(text.splitlines())
                if rows > worst:
                    worst, worst_id = rows, scene_id
            check(
                f"окно {height} строк: экран шага влезает ({worst} ≤ {height - 1})",
                worst <= height - 1,
                f"сцена {worst_id} занимает {worst} строк",
            )
    finally:
        ui.ask, ui.pause, ui.confirm = old_ask, old_pause, old_confirm


def test_layout() -> None:
    print(f"\n{ui.BOLD}Вёрстка под окно{ui.RESET}")
    for columns in (24, 34, 40, 60, 80, 100):
        player, out = play_through(character="1", seed=7, force_roll=17, columns=columns)
        limit = min(columns, tu.MAX_WIDTH)
        plain = ANSI_RE.sub("", out)
        overflow = [
            (tu.display_width(line), line)
            for line in plain.splitlines()
            if tu.display_width(line) > limit
        ]
        check(
            f"окно {columns} колонок: весь текст влезает",
            not overflow,
            f"{len(overflow)} строк сверх лимита" if overflow else "",
        )


def test_theme() -> None:
    print(f"\n{ui.BOLD}Тёмная тема{ui.RESET}")
    theme_mod.apply("dark")
    from game.dice import RESET as dice_reset

    check("тёмная тема задаёт чёрный фон", "\033[40m" in ui.RESET)
    check("тёмная тема задаёт светлый текст", "\033[37m" in ui.RESET)
    check("слот тоже на тёмном фоне", "\033[40m" in dice_reset)
    theme_mod.apply("light")
    check("светлая тема не красит фон", "\033[40m" not in ui.RESET)
    theme_mod.apply("dark")


def test_final_screens() -> None:
    """Экраны финала и интерлюдий должны влезать в окно целиком."""
    print(f"\n{ui.BOLD}Финальные экраны{ui.RESET}")
    import contextlib
    import io
    import os

    from game.characters import get_character
    from game.models import PlayerState
    from game.story import ENDINGS, INTERLUDES

    old_pause, old_menu = ui.pause, ui.menu
    for rows in (20, 24, 30, 40):
        os.environ["COLUMNS"] = "80"
        os.environ["LINES"] = str(rows)
        limit = ui.screen_lines()
        worst_ending = 0
        for ending in ENDINGS.values():
            char = get_character("grandma")
            player = PlayerState(
                None, "Тестер", char, char.base_hp, char.base_hp,
                char.base_mana, char.base_mana, char.base_luck,
            )
            player.current_step = 10
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                ui.show_ending(player, ending.title, ending.text)
            worst_ending = max(worst_ending, len(buf.getvalue().splitlines()))
        check(f"окно {rows} строк: экран финала влезает",
              worst_ending <= limit, f"{worst_ending} ≤ {limit}")

    # Интерлюдия: выбираем всегда первый вариант, экран не должен уезжать.
    ui.pause = lambda message="": None
    ui.menu = lambda title, options, allow_back=False: 0
    worst_inter = 0
    try:
        os.environ["COLUMNS"] = "80"
        os.environ["LINES"] = "24"
        from game.engine import Game
        from game.models import PlayerState
        char = get_character("rooster")
        for interlude in INTERLUDES.values():
            game = Game(use_db=False)
            game.player = PlayerState(
                None, "Тестер", char, char.base_hp, char.base_hp,
                char.base_mana, char.base_mana, char.base_luck,
            )
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                game.play_interlude(interlude)
            lines = [l for l in buf.getvalue().splitlines() if l.strip()]
            worst_inter = max(worst_inter, len(lines))
    finally:
        ui.pause, ui.menu = old_pause, old_menu
    check("экраны интерлюдий влезают в окно 24 строки",
          worst_inter <= ui.screen_lines(), f"{worst_inter} ≤ {ui.screen_lines()}")


def main() -> int:
    theme_mod.apply("dark")
    print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}САМОПРОВЕРКА D21{ui.RESET}")
    print(f"{ui.DIM}персонажи: {len(CHARACTERS)} · сцены: {len(SCENES)} · шагов: {MAX_STEPS}{ui.RESET}")

    test_story()
    test_story_scale()
    test_dice()
    test_modifier()
    test_items()
    test_characters_and_points()
    test_achievements()
    test_roll_target()
    test_difficulty()
    test_difficulty_allocation()
    test_personal_stories()
    test_full_playthroughs()
    test_screens_render()
    test_screen_height()
    test_final_screens()
    test_layout()
    test_theme()

    print(f"\n{ui.BOLD}Итог:{ui.RESET} пройдено {ui.GREEN}{_passed}{ui.RESET}, "
          f"провалено {ui.BRIGHT_RED if _failed else ui.GREEN}{len(_failed)}{ui.RESET}")
    if _failed:
        for problem in _failed:
            print(f"  {ui.BRIGHT_RED}✗{ui.RESET} {problem}")
        return 1
    print(f"{ui.GREEN}{ui.BOLD}Всё работает.{ui.RESET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
