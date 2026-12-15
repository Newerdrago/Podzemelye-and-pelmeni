"""Игровой движок: меню, создание персонажа, шаги сюжета, бой, ачивки, БД."""

from __future__ import annotations

import contextlib
import io
import json
import os
import random
import sys

from game import achievements as ach_mod
from game import checkpoints
from game import easter_eggs as egg_mod
from game import items as item_mod
from game import textutil as tu
from game import theme as theme_mod
from game import ui
from game.characters import get_character, list_characters
from game.db import Database, DatabaseUnavailable
from game.dice import RollResult, roll_d21
from game.difficulty import DIFFICULTIES, Difficulty, get_difficulty
from game.models import CharacterTemplate, Item, PlayerState
from game.personal_story import PERSONAL_STORIES
from game.story import (
    ENDINGS,
    MAX_STEPS,
    SCENES,
    START_SCENE,
    Action,
    Ending,
    Encounter,
    Interlude,
    Outcome,
    Scene,
    get_ending,
    get_interlude,
    get_scene,
)

ALLOCATION_POOL = 10


class Game:
    """Основной класс игры."""

    def __init__(self, *, db: Database | None = None, use_db: bool = True) -> None:
        self.player: PlayerState | None = None
        self.current_scene_id: str = START_SCENE
        self.db: Database | None = None
        self.db_ready = False
        self._db_warned = False
        self._result_lines: list[str] = []
        self._pending_death: Scene | None = None
        self._interludes_seen: set[int] = set()
        self._checkpoint_path = os.getenv("DND_SAVE_PATH")
        self._checkpoint_warned = False

        if use_db:
            self._init_db(db)

    # ------------------------------------------------------------------
    # База данных (PostgreSQL). Игра работает и без неё.
    # ------------------------------------------------------------------
    def _init_db(self, db: Database | None) -> None:
        db = db or Database()
        try:
            db.connect()
            db.init_schema()
        except DatabaseUnavailable as exc:
            # Короткая строка вместо простыни: полную причину показываем
            # только при DND_DEBUG=1.
            print(
                f"{ui.YELLOW}"
                f"{ui.wrap('⚠  PostgreSQL недоступен — играем без сохранений (docker compose up -d включит их).')}"
                f"{ui.RESET}"
            )
            if os.getenv("DND_DEBUG", "").strip() in ("1", "true", "yes", "да"):
                reason = " ".join(str(exc).split())
                if len(reason) > 200:
                    reason = reason[:200].rstrip() + "…"
                print(f"{ui.DIM}{ui.wrap('   ' + reason)}{ui.RESET}")
            try:
                db.close()
            except Exception:
                pass
            self.db = None
            self.db_ready = False
            return
        except Exception as exc:  # схема/права и т.п.
            print(f"\n{ui.YELLOW}{ui.wrap(f'⚠  БД подключилась, но не инициализировалась: {exc}')}{ui.RESET}")
            try:
                db.close()
            except Exception:
                pass
            self.db = None
            self.db_ready = False
            return

        self.db = db
        self.db_ready = True
        print(f"{ui.DIM}{ui.wrap('✔ PostgreSQL подключён — прогресс сохраняется.')}{ui.RESET}")

    def _db_call(self, method_name: str, *args, **kwargs):
        """Безопасный вызов метода БД: при ошибке отключаем сохранения."""
        if not self.db_ready or self.db is None:
            return None
        try:
            return getattr(self.db, method_name)(*args, **kwargs)
        except Exception as exc:
            self.db_ready = False
            if not self._db_warned:
                self._db_warned = True
                print(
                    f"\n{ui.YELLOW}⚠  Ошибка БД ({exc}). "
                    f"Продолжаем без сохранений.{ui.RESET}"
                )
            return None

    def _journal(self, text: str) -> None:
        """События принадлежат конкретной партии; веб-клиент получает их через OSC."""
        if self.player is None:
            return
        self.player.journal.append(text)
        if os.environ.get("DND_WEB") == "1":
            payload = json.dumps({"entry": text}, ensure_ascii=True)
            print(f"\033]7777;{payload}\007", end="", flush=True)

    def _journal_reset(self) -> None:
        if os.environ.get("DND_WEB") == "1":
            print("\033]7777;{\"reset\":true}\007", end="", flush=True)

    def _checkpoint(self) -> None:
        if self.player is None:
            return
        try:
            checkpoints.write(self._checkpoint_path, self.player, self.current_scene_id, self._interludes_seen)
        except (OSError, TypeError, ValueError):
            if not self._checkpoint_warned:
                self._checkpoint_warned = True
                print(ui.wrap("⚠ Не удалось сохранить партию на сервере."))

    def continue_game(self) -> None:
        saved = checkpoints.read(self._checkpoint_path)
        if saved is None:
            print(ui.wrap("Сохранение не найдено или повреждено."))
            ui.pause()
            return
        self.player, self.current_scene_id, self._interludes_seen = saved
        self._pending_death = None
        self._journal_reset()
        if os.getenv("DND_WEB") == "1":
            for entry in self.player.journal:
                print(f"\033]7777;{json.dumps({'entry': entry}, ensure_ascii=True)}\007", end="", flush=True)
        self.play()

    # ------------------------------------------------------------------
    # Главное меню
    # ------------------------------------------------------------------
    def run(self, autostart: bool = False) -> None:
        """Главное меню. autostart=True — сразу новая игра, без меню."""
        ui.enable_windows_ansi()
        ui.paint_background()

        first_loop = True
        while True:
            if autostart and first_loop:
                first_loop = False
                self.new_game()
                continue
            first_loop = False
            ui.clear_screen()
            ui.banner()
            theme_label = (
                "Светлая тема (для белого терминала)"
                if theme_mod.is_dark()
                else "Тёмная тема (по умолчанию)"
            )
            options = ["Новая игра", "Как играть (правила d21)", "Ачивки", theme_label]
            if checkpoints.read(self._checkpoint_path) is not None:
                options.insert(0, "Продолжить")
            if self.db_ready:
                options.append("История игроков (БД)")
            options.append("Выход")
            choice = ui.menu("Главное меню", options)

            label = options[choice]
            if label == "Продолжить":
                self.continue_game()
            elif label == "Новая игра":
                if checkpoints.read(self._checkpoint_path) is not None and not ui.confirm("Новая игра заменит сохранение. Продолжить?", default=False):
                    continue
                self.new_game()
            elif label.startswith("Как играть"):
                self.show_rules()
            elif label == "Ачивки":
                self.show_achievements()
            elif label.startswith(("Светлая тема", "Тёмная тема")):
                self.toggle_theme()
            elif label.startswith("История"):
                self.show_history()
            else:
                print(f"\n{ui.CYAN}До встречи в подземелье!{ui.RESET}\n")
                self._close()
                return

    def toggle_theme(self) -> None:
        """Переключает тёмную/светлую тему и перекрашивает весь экран."""
        new_theme = "light" if theme_mod.is_dark() else "dark"
        theme_mod.apply(new_theme)
        ui.paint_background()
        ui.clear_screen()
        name = "тёмная" if new_theme == "dark" else "светлая"
        print(f"\n{ui.GREEN}Тема переключена на {name}.{ui.RESET}")
        print(f"{ui.DIM}Чтобы тема запоминалась, задайте DND_THEME={new_theme}{ui.RESET}")
        ui.pause()

    def _close(self) -> None:
        if self.db is not None:
            try:
                self.db.close()
            except Exception:
                pass
            self.db = None
            self.db_ready = False

    # ------------------------------------------------------------------
    # Правила
    # ------------------------------------------------------------------
    def show_rules(self) -> None:
        ui.clear_screen()
        print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}ПРАВИЛА D21{ui.RESET}\n")
        print(
            ui.wrap(
                f"Игра идёт до {MAX_STEPS} шагов. На каждом шаге ты выбираешь действие, "
                "а исход решает кубик d21 — он крутится как казино-слот.\n\n"
                "Шкала d21 (итог броска):\n"
                "  • 1-2   — КРИТИЧЕСКИЙ ПРОВАЛ\n"
                "  • 3-5   — ПРОВАЛ\n"
                "  • 6-16  — УСПЕХ\n"
                "  • 17-19 — ХОРОШИЙ УСПЕХ\n"
                "  • 20-21 — КРИТИЧЕСКИЙ УСПЕХ (джекпот)\n\n"
                "АВТОМАТИЧЕСКИЙ МОДИФИКАТОР: к броску d21 автоматически "
                "прибавляется модификатор характеристики, от которой идёт "
                "проверка. Формула: модификатор = (характеристика - 5) // 2.\n"
                "То есть 5 — это +0, 7 — это +1, 10 — это +2, 13 — это +4.\n\n"
                "Характеристики:\n"
                "  • HP — здоровье и грубая сила\n"
                "  • МАНА — хитрость, магия и красноречие\n"
                "  • УДАЧА — ловкость, везение и всё остальное\n\n"
                "При создании персонажа ты распределяешь 5–15 очков в зависимости от сложности между "
                "HP, маной и удачей. Очки добавляются к базовым значениям "
                "персонажа и сразу повышают автоматические модификаторы.\n\n"
                "Предметы из инвентаря можно использовать в любой момент "
                "(это не расходует шаг): лечение, мана, бонус к следующему "
                "броску, бонус к урону в бою, удача.\n\n"
                "Ачивки выдаются за события и сохраняются в PostgreSQL.\n\n"
                "ОФОРМЛЕНИЕ: игра запускается в тёмной теме (чёрный фон, "
                "светлый текст). Переключить можно в главном меню или "
                "переменной окружения DND_THEME=dark|light."
            )
        )
        ui.pause()

    # ------------------------------------------------------------------
    # Ачивки / история
    # ------------------------------------------------------------------
    def show_achievements(self) -> None:
        ui.clear_screen()
        print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}ВСЕ АЧИВКИ ({len(ach_mod.all_achievements())}){ui.RESET}\n")
        unlocked = self.player.achievements if self.player else set()
        for a in ach_mod.all_achievements():
            mark = f"{ui.GREEN}[✔]{ui.RESET}" if a.code in unlocked else f"{ui.DIM}[ ]{ui.RESET}"
            color = ui.BRIGHT_YELLOW if a.code in unlocked else ui.RESET
            prefix = " "
            mark_width = tu.display_width(prefix + " [x] ")
            for idx, line in enumerate(
                tu.hanging(a.title, a.description, ui.term_width() - mark_width, indent=0)
            ):
                if idx == 0:
                    print(f"{prefix}{mark} {color}{line}{ui.RESET}")
                else:
                    print(f"{prefix}    {ui.DIM}{line}{ui.RESET}")
        if self.db_ready and self.player and self.player.player_id:
            rows = self._db_call("list_achievements", self.player.player_id) or []
            if rows:
                print(f"\n{ui.DIM}Из базы данных (текущий герой): {len(rows)}{ui.RESET}")
        ui.pause()

    def show_history(self) -> None:
        if not (self.db_ready and self.db):
            return
        rows = self._db_call("list_recent_players", 10) or []
        ui.clear_screen()
        print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}ПОСЛЕДНИЕ ГЕРОИ (PostgreSQL){ui.RESET}\n")
        if not rows:
            print("  Пока пусто.")
        for r in rows:
            status = "жив" if r["is_alive"] and not r["finished"] else (
                "финал: " + (r["ending"] or "—")
            )
            text = tu.wrap(
                f"#{r['id']} {r['name']} ({r['character_name']}) — "
                f"HP {r['hp']}/{r['max_hp']}, шаг {r['current_step']}/{MAX_STEPS}, {status}",
                ui.term_width(),
                indent="  ",
            )
            print(text)
        ui.pause()

    # ------------------------------------------------------------------
    # Создание персонажа
    # ------------------------------------------------------------------
    def new_game(self) -> None:
        ui.clear_screen()
        ui.show_intro_lore()
        print()

        raw = ui.ask(f"{ui.BOLD}{ui.wrap('Как зовут героя?')} {ui.RESET}").strip()
        name = raw or "Безымянный Герой"

        character = self.choose_character()
        if character is None:
            return

        player = PlayerState(
            player_id=None,
            name=name,
            character=character,
            hp=character.base_hp,
            max_hp=character.base_hp,
            mana=character.base_mana,
            max_mana=character.base_mana,
            luck=character.base_luck,
        )
        difficulty = self.choose_difficulty()
        player.flags["difficulty"] = difficulty.id
        # Базовый инвентарь кладём копиями.
        player.inventory = [item_mod_item_copy(i) for i in character.base_inventory]

        self.distribute_points(player)
        player.hp = player.max_hp
        player.mana = player.max_mana
        player.clamp()

        self.player = player
        self._interludes_seen.clear()
        self._journal_reset()
        self._journal(f"Я — {player.name}, {player.character.name}. Начинаю приключение. Сложность: {difficulty.title}.")
        self.current_scene_id = START_SCENE
        self._checkpoint()

        if self.db_ready:
            self._db_call("create_player", player)

        ui.clear_screen()
        print(f"{ui.BOLD}{ui.wrap(f'Итак, {player.name} — {player.character.name}.')}{ui.RESET}")
        print(ui.wrap(self.difficulty_line()))
        # В низком окне описание персонажа не показываем: главное — панель.
        if ui.term_height() >= 24:
            print(f"{ui.DIM}{ui.wrap(player.character.description)}{ui.RESET}")
        ui.show_player_panel(player, compact=ui.term_height() < 30)
        ui.pause("Нажми Enter, чтобы начать приключение...")

        self.play()

    def choose_difficulty(self) -> Difficulty:
        """Выбор после персонажа, до распределения характеристик."""
        ui.clear_screen()
        print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}{ui.wrap('УРОВЕНЬ СЛОЖНОСТИ')}{ui.RESET}")
        print(ui.wrap("Поправка добавляется ко всем броскам d21, включая бой и личные выборы."))
        labels = [f"{d.title}: {ALLOCATION_POOL + d.allocation_bonus} очков, d21 {d.roll_modifier:+d}"
                  for d in DIFFICULTIES]
        idx = ui.menu("Выбери сложность", labels)
        return DIFFICULTIES[idx]

    def difficulty(self) -> Difficulty:
        assert self.player is not None
        return get_difficulty(self.player.flags.get("difficulty"))

    def difficulty_line(self) -> str:
        d = self.difficulty()
        return f"Сложность: {d.title} ({d.roll_modifier:+d} к d21)"

    @staticmethod
    def roll_target_text(modifier: int) -> str:
        """Сколько на грани d21 нужно для общего результата 6 и выше."""
        raw_min = 6 - modifier
        if raw_min <= 1:
            return "Цель: любая грань d21 (1–21)"
        if raw_min > 21:
            return "Цель: успех недостижим с текущими бонусами"
        return f"Цель: выбросить {raw_min} или больше на d21"

    def prepare_roll(self, label: str, stat: str, bonus: int = 0, *,
                     personal: bool = False, extra: str = "") -> str:
        """Показать цель до фактического броска и дождаться Enter."""
        assert self.player is not None
        stat_mod = self.player.modifier(stat)
        diff = self.difficulty()
        total_mod = stat_mod + diff.roll_modifier + bonus
        target = self.roll_target_text(total_mod)
        labels = {"hp": "HP", "mana": "МАНА", "luck": "УДАЧА"}
        ui.clear_screen()
        print(f"{ui.BOLD}{ui.BRIGHT_CYAN}{ui.wrap('ПОДГОТОВКА БРОСКА D21')}{ui.RESET}")
        print(ui.wrap(f"Действие: {label}"))
        print(ui.wrap(f"{labels.get(stat, stat)}: {stat_mod:+d} | сложность: {diff.roll_modifier:+d}"))
        if bonus:
            print(ui.wrap(f"Дополнительный бонус: {bonus:+d}"))
        if extra:
            print(ui.wrap(extra))
        print(ui.wrap(f"Всего к кубику: {total_mod:+d}. Для успеха итог должен быть не ниже 6."))
        print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}{ui.wrap(target)}{ui.RESET}")
        if personal:
            print(ui.wrap("Личный выбор сохранится при любом результате; успех даёт награду."))
        ui.pause("Enter — бросить d21")
        ui.clear_screen()
        return target

    def choose_character(self) -> CharacterTemplate | None:
        while True:
            ui.clear_screen()
            chars = list_characters()
            print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}ВЫБОР ПЕРСОНАЖА{ui.RESET}\n")
            width = ui.term_width()
            # Карточки занимают больше строк на узком экране из-за переноса.
            # Считаем фактическую высоту, а не только высоту окна.
            full_height = 4  # заголовок, пустая строка, «назад» и приглашение
            for c in chars:
                stats = f"HP {c.base_hp} | Мана {c.base_mana} | Удача {c.base_luck}"
                items_line = "Предметы: " + ", ".join(it.name for it in c.base_inventory)
                full_height += 1
                full_height += len(tu.wrap(c.tagline, width - 6, indent='     ').splitlines())
                full_height += len(tu.wrap(stats + ' | ' + items_line, width - 6, indent='     ').splitlines())
            compact = full_height > ui.screen_lines()
            for i, c in enumerate(chars, start=1):
                stats = f"HP {c.base_hp} | Мана {c.base_mana} | Удача {c.base_luck}"
                if compact:
                    # Одна строка на героя: имя + статы.
                    line = f"  {i}. {c.name} — {stats}"
                    print(f"{ui.BOLD}{tu.truncate(line, width)}{ui.RESET}")
                    continue
                print(f"  {ui.CYAN}{i}.{ui.RESET} {ui.BOLD}{c.name}{ui.RESET}")
                print(f"{ui.DIM}{tu.wrap(c.tagline, width - 6, indent='     ')}{ui.RESET}")
                items_line = "Предметы: " + ", ".join(it.name for it in c.base_inventory)
                print(
                    f"{ui.DIM}"
                    f"{tu.wrap(stats + ' | ' + items_line, width - 6, indent='     ')}"
                    f"{ui.RESET}"
                )
            print(f"  {ui.CYAN}0.{ui.RESET} Назад в меню")
            if compact:
                print(f"{ui.DIM}{ui.wrap('Окно низкое — карточки сокращены. Растяни окно, чтобы увидеть описания.')}{ui.RESET}")

            raw = ui.ask(f"{ui.YELLOW}> {ui.RESET}").strip()
            if raw == "0":
                return None
            if raw.isdigit() and 1 <= int(raw) <= len(chars):
                chosen = get_character(chars[int(raw) - 1].id)
                ui.clear_screen()
                print(f"{ui.BOLD}{chosen.name}{ui.RESET}\n")
                print(ui.wrap(chosen.description))
                print()
                if ui.confirm("Берёшь этого героя?"):
                    return chosen
                continue
            print(f"{ui.RED}{ui.wrap('Некорректный выбор.')}{ui.RESET}")

    def distribute_points(self, player: PlayerState) -> None:
        """Распределение очков с учётом выбранной сложности."""
        level = get_difficulty(player.flags.get("difficulty"))
        total_points = ALLOCATION_POOL + level.allocation_bonus
        pool = total_points
        added = {"hp": 0, "mana": 0, "luck": 0}

        while True:
            ui.clear_screen()
            print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}РАСПРЕДЕЛЕНИЕ ОЧКОВ{ui.RESET}")
            if ui.term_height() < 30:
                print(ui.wrap(f"{level.title}: всего {total_points} очков для HP, маны и удачи."))
            else:
                print(
                    ui.wrap(
                        f"Сложность: {level.title}. У тебя есть {total_points} очков. "
                        "Распредели их между HP, маной и удачей — они усилят модификаторы."
                    )
                )
            print()
            base = player.character
            rows = [
                ("HP", ui.GREEN, base.base_hp, added["hp"]),
                ("Мана", ui.BLUE, base.base_mana, added["mana"]),
                ("Удача", ui.BRIGHT_YELLOW, base.base_luck, added["luck"]),
            ]
            width = ui.term_width()
            # В узком окне показываем короткую строку без развёрнутой формулы.
            compact = width < 44
            for label, color, base_value, extra in rows:
                total = base_value + extra
                mod = _fmt_mod((total - 5) // 2)
                if compact:
                    line = f"  {label}: {total} (мод. {mod})"
                else:
                    line = f"  {label}: {base_value} + {extra} = {total}  (мод. {mod})"
                print(f"{color}{ui.wrap(line)}{ui.RESET}")
            print(f"\n  {ui.BOLD}Осталось очков: {pool}{ui.RESET}\n")

            if pool == 0:
                if ui.confirm("Всё распределено. Начать игру?"):
                    break
                # Дать возможность перераспределить.
                pool = total_points
                added = {"hp": 0, "mana": 0, "luck": 0}
                continue

            options = [
                "Добавить 1 очко в HP",
                "Добавить 1 очко в Ману",
                "Добавить 1 очко в Удачу",
                f"Раскидать оставшиеся {pool} очков случайно",
            ]
            choice = ui.menu("Куда вложить очко?", options)
            if choice == 0:
                added["hp"] += 1
            elif choice == 1:
                added["mana"] += 1
            elif choice == 2:
                added["luck"] += 1
            else:
                keys = ["hp", "mana", "luck"]
                for _ in range(pool):
                    added[random.choice(keys)] += 1
                pool = 0
                continue
            pool -= 1

        player.max_hp = player.character.base_hp + added["hp"]
        player.hp = player.max_hp
        player.max_mana = player.character.base_mana + added["mana"]
        player.mana = player.max_mana
        player.luck = player.character.base_luck + added["luck"]
        player.flags["allocated"] = dict(added)

    # ------------------------------------------------------------------
    # Основной цикл истории
    # ------------------------------------------------------------------
    def play(self) -> None:
        assert self.player is not None
        player = self.player

        # Ачивка за первый выбор — сюжет начался.
        self._grant(ach_mod.check_after_step(player, 1))
        self._save()

        while not player.finished and player.is_alive:
            scene = get_scene(self.current_scene_id)
            player.current_step = scene.step
            self._grant(ach_mod.check_after_step(player, scene.step))
            self._save()

            # Короткое событие между шагами (шаг при этом не тратится).
            self.maybe_play_interlude(scene.step)
            self.maybe_play_personal_arc(scene.step)
            if player.finished or not player.is_alive:
                break

            self._checkpoint()
            action = self.present_scene(scene)
            if action is None:  # игрок вышел
                return

            self._journal(f"Шаг {scene.step} — {scene.title}. Я выбираю: {action.label}.")
            outcome = self.resolve_action(scene, action)
            if scene.encounter is None:
                self._journal(f"Итог: {outcome.text}")
            if player.finished or not player.is_alive:
                break
            if scene.encounter is not None:
                # Бой уже применил исход и перевёл игрока в следующую сцену.
                # Нельзя повторно применять его прелюдию и старый переход.
                if not ui.confirm("Шаг завершён. Идём дальше?", default=True):
                    if ui.confirm("Точно закончить приключение сейчас?", default=False):
                        self.finish("ending_wanderer", scene=scene)
                        return
                continue

            _, outcome_lines = self._capture(self.apply_outcome, outcome, scene)
            self._print_result_screen(outcome_lines)
            if getattr(self, "_pending_death", None) is not None:
                scene_for_death = self._pending_death
                self._pending_death = None
                ui.pause()
                self.finish(self.pick_death_ending(scene_for_death), scene=scene_for_death)
                return
            if player.finished or not player.is_alive:
                break

            nxt = outcome.next_scene or scene.fallback_next
            if nxt == "victory" or nxt in ENDINGS:
                # Иначе финал сразу сотрёт последний результат броска.
                ui.pause()
            if self._goto(nxt, scene):
                return

            if not ui.confirm("Шаг завершён. Идём дальше?", default=True):
                if ui.confirm("Точно закончить приключение сейчас?", default=False):
                    self.finish("ending_wanderer", scene=scene)
                    return

        if not player.finished:
            self.finish(self.pick_death_ending(get_scene(self.current_scene_id)))

    # ------------------------------------------------------------------
    # Переходы, интерлюдии, выбор концовки
    # ------------------------------------------------------------------
    def _goto(self, nxt: str | None, scene: Scene) -> bool:
        """Переход к следующей сцене. True — партия закончена."""
        player = self.player
        assert player is not None

        if not nxt:
            self.finish(self.pick_death_ending(scene), scene=scene)
            return True

        # Финал: «victory» — это победная развилка, остальные — коды концовок.
        if nxt == "victory":
            self.finish(self.pick_victory_ending(), scene=scene)
            return True
        if nxt in ENDINGS:
            self.finish(nxt, scene=scene)
            return True
        if nxt in SCENES:
            self.current_scene_id = nxt
            self._checkpoint()
            return False

        self.finish("death_generic", scene=scene)
        return True

    def pick_death_ending(self, scene: Scene | None) -> str:
        """Какая концовка-поражение подходит к обстоятельствам смерти."""
        player = self.player
        assert player is not None
        flags = player.flags
        if scene is not None and scene.encounter is not None:
            return scene.encounter.defeat_ending or "death_mushroom"
        if flags.get("partly_spore") or flags.get("spore_sick"):
            return "death_spore"
        if flags.get("frozen"):
            return "death_freeze"
        if scene is not None and scene.id.startswith(("s7_spore", "s2_swamp")):
            return "death_spore"
        return "death_generic"

    def pick_victory_ending(self) -> str:
        """Победная концовка зависит от флагов, собранных по пути, и героя."""
        player = self.player
        assert player is not None
        flags = player.flags

        # Стал грибом поневоле — «победа» своеобразная.
        if flags.get("partly_spore") and not flags.get("mercy_route"):
            return "ending_spore_king"
        # Милосердие / суд / договор — король остаётся жить.
        if flags.get("mercy_route") or flags.get("boss_softened") or flags.get("court_won"):
            return "victory_mercy"

        char_id = getattr(player.character, "id", "")
        if char_id == "rooster":
            return "victory_rooster"
        if char_id == "grandma":
            return "victory_grandma"
        if char_id == "werewolf":
            return "victory_werewolf"

        if flags.get("robbery") or flags.get("key_stolen"):
            return "ending_thief"
        return "victory_hero"

    def maybe_play_personal_arc(self, step: int) -> None:
        """Десять личных развилок не тратят шаг, но запоминают выбор героя."""
        player = self.player
        assert player is not None
        if step < 1 or step > MAX_STEPS or (step - 1) % 10:
            return
        index = (step - 1) // 10
        story = PERSONAL_STORIES.get(player.character.id)
        key = f"personal_branch_{index}"
        if story is None or index >= len(story.arcs) or key in player.flags:
            return
        arc = story.arcs[index]
        ui.clear_screen()
        print(f"{ui.BOLD}{ui.BRIGHT_CYAN}{ui.wrap(f'ЛИЧНАЯ ИСТОРИЯ {index + 1}/10 — {story.title}')}{ui.RESET}")
        print(f"{ui.BOLD}{ui.hr()}{ui.RESET}")
        print(ui.wrap(f"{arc.companion}: {arc.problem}"))
        idx = ui.menu("Твоё решение?", [arc.together, arc.alone])

        # Выбор сохраняется независимо от удачи: кубик влияет на награду,
        # а не подменяет решение игрока. Флаги используются до самого финала.
        stat = player.character.main_stat
        modifier = player.modifier(stat) + self.difficulty().roll_modifier
        target = self.prepare_roll(arc.together if idx == 0 else arc.alone, stat, personal=True)
        print(ui.wrap(self.difficulty_line()))
        result = roll_d21(modifier=modifier, stat_name=player.character.main_stat,
                          reason="Личный выбор", compact=ui.term_height() < 34)
        player.rolls_history.append(result.total)
        player.flags[key] = "together" if idx == 0 else "alone"
        if result.is_success():
            if idx == 0:
                player.hp = min(player.max_hp, player.hp + 2)
            else:
                player.flags["next_roll_bonus"] = int(player.flags.get("next_roll_bonus", 0)) + 2
        player.clamp()
        summary = arc.together_effect if idx == 0 else arc.alone_effect
        self._journal(f"Личная история {index + 1}: {arc.companion}. Я выбираю: {arc.together if idx == 0 else arc.alone}. {summary} Бросок: {result.label}.")
        self._grant(ach_mod.check_personal(player))
        self._grant(ach_mod.check_after_roll(player, result.outcome))
        bonus = ("Союз помогает восстановить до 2 HP." if idx == 0
                 else "+2 к следующему броску.") if result.is_success() else "Выбор сохранён, но награда не получена."
        self._result_lines = [
            ui.wrap(f"🎲 d21: {result.raw} {result.modifier:+d} = {result.total}"),
            ui.wrap(f"Исход: {result.label}"),
            ui.wrap(target),
            ui.wrap(self.difficulty_line()),
        ]
        self._print_result_screen(ui.wrap(summary).splitlines() + ui.wrap(bonus).splitlines())
        self._save()
        ui.pause()

    def personal_scene_text(self, scene: Scene) -> str:
        """Контекст общего события зависит от героя и уже принятого решения."""
        player = self.player
        assert player is not None
        story = PERSONAL_STORIES.get(player.character.id)
        index = (scene.step - 1) // 10
        if story is None or not 0 <= index < len(story.arcs):
            return scene.text
        arc = story.arcs[index]
        choice = player.flags.get(f"personal_branch_{index}")
        if choice in ("together", "alone"):
            consequence = arc.together_effect if choice == "together" else arc.alone_effect
            # Контекст чередуется с самим событием, чтобы не повторять его
            # перед каждым выбором и не скрывать исходную историю.
            if scene.step % 10 in (2, 5, 9):
                return f"{arc.companion}: {consequence} {scene.text}"
        if scene.step == 1:
            return f"{story.motivation} {scene.text}"
        return scene.text

    def maybe_play_interlude(self, step: int) -> None:
        """Проигрывает интерлюдию перед шагом, если она есть и ещё не была."""
        if step in self._interludes_seen:
            return
        interlude = get_interlude(step)
        if interlude is None:
            return
        self._interludes_seen.add(step)
        self.play_interlude(interlude)

    def play_interlude(self, interlude: Interlude) -> None:
        """Короткая сценка между шагами: выбор без броска, шаг не тратится."""
        player = self.player
        assert player is not None
        if not interlude.choices:
            return

        ui.clear_screen()
        header = f"МЕЖДУ ШАГАМИ — {interlude.title}"
        print(f"{ui.BOLD}{ui.BRIGHT_CYAN}{ui.wrap(header)}{ui.RESET}")
        print(f"{ui.BOLD}{ui.hr()}{ui.RESET}")

        # Текст интерлюдии обрезаем по бюджету экрана, чтобы ничего не уехало.
        budget = ui.screen_lines() - 6 - len(interlude.choices)
        lines = ui.wrap(interlude.text).splitlines()
        if len(lines) > max(1, budget):
            lines = lines[: max(1, budget - 1)] + ["…"]
        print("\n".join(lines))

        idx = ui.menu("Что делаешь?", [c.label for c in interlude.choices])
        choice = interlude.choices[idx]
        self._journal(f"Между шагами — {interlude.title}. Я выбираю: {choice.label}. {choice.text}")

        hp_before, mana_before, luck_before = player.hp, player.mana, player.luck
        for item in choice.items:
            if item_mod.find_item_index(player, item.id) is None:
                item_mod.add_item(player, item)
        player.hp += choice.hp
        player.mana += choice.mana
        player.luck += choice.luck
        for key, value in choice.flags.items():
            player.flags[key] = value
        player.clamp()

        ui.clear_screen()
        print(f"{ui.BOLD}{ui.BRIGHT_CYAN}{ui.wrap(header)}{ui.RESET}")
        print(f"{ui.BOLD}{ui.hr()}{ui.RESET}")
        print(ui.wrap(choice.text))
        ui.print_stat_change(
            hp_delta=player.hp - hp_before,
            mana_delta=player.mana - mana_before,
            luck_delta=player.luck - luck_before,
        )
        self._save()
        ui.pause()

    @staticmethod
    def _capture(func, *args, **kwargs) -> tuple[object, list[str]]:
        """Выполняет функцию, перехватывая её вывод (список строк)."""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            result = func(*args, **kwargs)
        text = buffer.getvalue()
        lines = text.rstrip("\n").splitlines() if text.strip() else []
        return result, lines

    def _print_result_screen(self, outcome_lines: list[str]) -> None:
        """Печатает бросок + ачивки + последствия одним экраном.

        Экран всегда влезает в окно, поэтому терминал не прокручивается
        и вид не «уезжает» после выбора действия.
        """
        budget = ui.screen_lines()
        blocks = list(getattr(self, "_result_lines", [])) + list(outcome_lines)
        lines = [line for block in blocks for line in (block.splitlines() or [""])]
        self._result_lines = []
        if not lines:
            return
        if len(lines) > budget:
            lines = lines[: max(1, budget - 1)] + [f"{ui.DIM}…{ui.RESET}"]
        # Очищаем экран: результат действия — это отдельный экран,
        # поэтому ничего не дописывается вниз и вид не уезжает.
        ui.clear_screen()
        for line in lines:
            print(line)

    @staticmethod
    def _panel_height(player: PlayerState, compact: bool) -> int:
        """Сколько строк занимает панель героя (для расчёта бюджета экрана)."""
        width = ui.term_width()
        if compact:
            height = 3  # рамка + имя + статы
            mods = (
                f"мод. {player.modifier('hp')} / {player.modifier('mana')} / "
                f"{player.modifier('luck')}   🎒 предметов: {len(player.inventory)}"
            )
            height += 1 if tu.display_width(mods) <= width else 2
            return height + 1
        # Полная панель: рамка, имя, таглайн, статы, модификаторы,
        # разделитель, «Инвентарь», пункты, рамка.
        stats_full = tu.display_width(
            f"   HP: {player.hp}/{player.max_hp}   Мана: {player.mana}/{player.max_mana}   "
            f"Удача: {player.luck}   Шаг: {player.current_step}/{MAX_STEPS}"
        )
        stats_lines = 1 if stats_full <= width else 2
        items = 0
        for item in player.inventory:
            items += len(tu.hanging(f"1. {item.name}", item.description, width, indent=3))
        return 3 + stats_lines + 1 + 2 + max(1, items)

    def present_scene(self, scene: Scene) -> Action | None:
        assert self.player is not None
        player = self.player

        ui.clear_screen()
        header = f"ШАГ {scene.step}/{MAX_STEPS} — {scene.title}"

        # Экран должен влезать в окно целиком: иначе терминал прокручивается
        # и всё «смещается вниз» после каждого выбора.
        # -1: на экране остаётся место под строку ввода (приглашение ">").
        budget = ui.screen_lines() - 1
        header_text = ui.wrap(header)
        # +2: пустая строка-отбивка после шапки и разделитель под заголовком.
        header_lines = len(header_text.splitlines()) + 2

        # Панель героя и меню: считаем их высоту заранее.
        compact = ui.term_height() < 32
        panel_height = self._panel_height(player, compact)
        # Пункты меню могут переноситься на несколько строк на телефоне.
        labels = [a.label for a in scene.actions]
        labels.append("Использовать предмет из инвентаря" if scene.encounter
                      else "🎒 Использовать предмет из инвентаря")
        egg = egg_mod.available(player, scene.step) if scene.encounter is None else None
        if egg:
            labels.append(egg.option)
        menu_title = "Что делаешь перед финальной битвой?" if scene.encounter else "Что делаешь?"
        actions_height = 2 + len(ui.wrap(menu_title).splitlines())  # пустая строка и ввод
        for i, label in enumerate(labels, start=1):
            available = max(8, ui.term_width() - tu.display_width(f"  {i}. "))
            actions_height += len(tu.wrap_display(label, available))

        text_budget = max(1, budget - header_lines - panel_height - actions_height)
        scene_text = ui.wrap(self.personal_scene_text(scene))
        lines = scene_text.splitlines()
        if len(lines) > text_budget:
            if text_budget <= 2:
                scene_text = "…"
            else:
                keep = text_budget - 1
                scene_text = "\n".join(lines[:keep]).rstrip() + "\n…"

        # Разделитель перед панелью добавляет одну строку — учтём её.
        if len(scene_text.splitlines()) + header_lines + panel_height >= budget:
            scene_text = "…"

        print(f"{ui.BOLD}{ui.BRIGHT_CYAN}{header_text}{ui.RESET}")
        print(f"{ui.BOLD}{ui.hr()}{ui.RESET}")
        print(scene_text)
        ui.show_player_panel(player, compact=compact)

        if scene.encounter is not None:
            # Финал: сначала выбор перед боем, потом сам бой.
            options = [a.label for a in scene.actions]
            options.append("Использовать предмет из инвентаря")
            idx = ui.menu("Что делаешь перед финальной битвой?", options)
            if idx == len(scene.actions):
                self.use_inventory_menu()
                return self.present_scene(scene)
            action = scene.actions[idx]
            # Действие перед боем всегда успешно/провал — но бой начинается в любом случае.
            return action

        options = [a.label for a in scene.actions]
        options.append("🎒 Использовать предмет из инвентаря")
        if egg:
            options.append(egg.option)
        idx = ui.menu("Что делаешь?", options)
        if idx == len(scene.actions):
            self.use_inventory_menu()
            self._checkpoint()
            return self.present_scene(scene)
        if egg and idx == len(scene.actions) + 1:
            count, reward = egg_mod.discover(player, egg)
            self._journal(f"Пасхалка {count}/4: {egg.finding}")
            ui.clear_screen()
            print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}{ui.wrap('✨ НАЙДЕНА ПАСХАЛКА!')}{ui.RESET}")
            print(ui.wrap(egg.finding))
            print(ui.wrap(f"Найдено звёздочек: {count}/4."))
            if reward:
                print(ui.wrap("🎁 Все пасхалки найдены! В инвентарь добавлен редкий Звёздный пельмень: +7 к следующему броску d21, одно использование."))
                self._journal("Я собрал все четыре звёздочки и получил редкий Звёздный пельмень (+7 к одному броску d21).")
                self._grant(ach_mod._unlock_matching(player, ["easter_collector"]))
            self._save()
            self._checkpoint()
            ui.pause()
            return self.present_scene(scene)
        return scene.actions[idx]

    # ------------------------------------------------------------------
    # Бросок и последствия
    # ------------------------------------------------------------------
    def resolve_action(self, scene: Scene, action: Action) -> Outcome:
        assert self.player is not None
        player = self.player

        # Действие без броска (например, «уйти по-английски»).
        if not action.requires_roll and action.plain_outcome is not None:
            ui.clear_screen()
            print(f"{ui.BOLD}{ui.wrap('Ты решаешь: ' + action.label)}{ui.RESET}")
            return action.plain_outcome

        modifier = player.modifier(action.stat)
        bonus = int(player.flags.pop("next_roll_bonus", 0))
        total_modifier = modifier + bonus + self.difficulty().roll_modifier

        target = self.prepare_roll(action.label, action.stat, bonus)
        print(ui.wrap(self.difficulty_line()))
        # Бросок печатаем сразу (в высоком окне — с анимацией слота).
        result = roll_d21(
            modifier=total_modifier,
            stat_name=action.stat,
            reason=action.reason or action.label,
            compact=ui.term_height() < 34,
        )
        player.rolls_history.append(result.total)

        outcome = self.pick_outcome(action, result)

        # Серии успехов (для ачивки «Везунчик»).
        if result.is_success():
            player.flags["success_streak"] = int(player.flags.get("success_streak", 0)) + 1
        else:
            player.flags["success_streak"] = 0

        _, ach_lines = self._capture(
            self._grant, ach_mod.check_after_roll(player, result.outcome)
        )
        # Результат остаётся на экране последствий, а не исчезает сразу
        # после анимации. Трёхбарабанный слот показывает один бросок d21.
        sign = f"{result.modifier:+d}"
        roll_line = f"🎲 d21: {result.raw} {sign} = {result.total}"
        outcome_line = f"Исход: {result.label}"
        self._result_lines = [
            f"{ui.BOLD}{ui.wrap(roll_line)}{ui.RESET}",
            f"{result.color}{ui.BOLD}{ui.wrap(outcome_line)}{ui.RESET}",
            f"{ui.DIM}{ui.wrap(target)}{ui.RESET}",
            f"{ui.DIM}{ui.wrap(self.difficulty_line())}{ui.RESET}",
        ] + ach_lines
        self.log_action(scene, action, result)
        self._save()

        # Если сцена — финальный бой: сначала применяем прелюдию (баффы,
        # флаги вроде mercy_route), затем запускаем сам бой.
        if scene.encounter is not None:
            _, outcome_lines = self._capture(self.apply_outcome, outcome, scene)
            self._print_result_screen(outcome_lines)
            if player.is_alive and not player.finished:
                ui.pause()
                self.combat(scene.encounter, scene)
            return outcome

        return outcome

    @staticmethod
    def pick_outcome(action: Action, result: RollResult) -> Outcome:
        """Подбор исхода: точный тир, иначе ближайший доступный."""
        from game.dice import (
            OUTCOME_CRIT_FAIL,
            OUTCOME_CRIT_SUCCESS,
            OUTCOME_FAIL,
            OUTCOME_GOOD_SUCCESS,
            OUTCOME_SUCCESS,
        )

        fallback_chain = {
            OUTCOME_CRIT_SUCCESS: [OUTCOME_CRIT_SUCCESS, OUTCOME_GOOD_SUCCESS, OUTCOME_SUCCESS, OUTCOME_FAIL],
            OUTCOME_GOOD_SUCCESS: [OUTCOME_GOOD_SUCCESS, OUTCOME_CRIT_SUCCESS, OUTCOME_SUCCESS, OUTCOME_FAIL],
            OUTCOME_SUCCESS: [OUTCOME_SUCCESS, OUTCOME_GOOD_SUCCESS, OUTCOME_CRIT_SUCCESS, OUTCOME_FAIL],
            OUTCOME_FAIL: [OUTCOME_FAIL, OUTCOME_CRIT_FAIL, OUTCOME_SUCCESS],
            OUTCOME_CRIT_FAIL: [OUTCOME_CRIT_FAIL, OUTCOME_FAIL, OUTCOME_SUCCESS],
        }
        for tier in fallback_chain[result.outcome]:
            if tier in action.outcomes:
                return action.outcomes[tier]
        # Крайний случай — первое, что есть.
        return next(iter(action.outcomes.values()))

    def apply_outcome(self, outcome: Outcome, scene: Scene) -> None:
        assert self.player is not None
        player = self.player

        print(f"{ui.RESET}{ui.wrap(outcome.text)}\n")

        hp_before, mana_before, luck_before = player.hp, player.mana, player.luck

        if outcome.heal_full:
            player.hp = player.max_hp
        player.hp += outcome.hp
        player.mana += outcome.mana
        player.luck += outcome.luck

        for item in outcome.items:
            existing = item_mod.find_item_index(player, item.id)
            if existing is None:
                item_mod.add_item(player, item)
                print(f"{ui.BRIGHT_GREEN}{ui.wrap(f'  🎁 Получен предмет: {item.name}')}{ui.RESET}")
            else:
                print(f"{ui.DIM}{ui.wrap(f'  🎁 Найден ещё один: {item.name}')}{ui.RESET}")
                item_mod.add_item(player, item)

        for key, value in outcome.flags.items():
            player.flags[key] = value

        player.clamp()
        ui.print_stat_change(
            hp_delta=player.hp - hp_before,
            mana_delta=player.mana - mana_before,
            luck_delta=player.luck - luck_before,
        )

        if not player.is_alive:
            print(f"\n{ui.BRIGHT_RED}{ui.BOLD}{ui.wrap('Ты падаешь без сил...')}{ui.RESET}")
            self._pending_death = scene

    # ------------------------------------------------------------------
    # Инвентарь
    # ------------------------------------------------------------------
    def use_inventory_menu(self) -> None:
        assert self.player is not None
        player = self.player
        while True:
            ui.clear_screen()
            print(f"{ui.BOLD}{ui.BRIGHT_YELLOW}🎒 ИНВЕНТАРЬ{ui.RESET}\n")
            if not player.inventory:
                print(ui.wrap("  Инвентарь пуст. Совсем нечем помочь герою."))
                ui.pause()
                return
            for i, item in enumerate(player.inventory, start=1):
                prefix = f"  {i}. "
                lines = tu.hanging(
                    item.name,
                    item.description,
                    ui.term_width() - tu.display_width(prefix),
                    indent=0,
                )
                print(
                    f"{prefix}{ui.BOLD}{lines[0]}{ui.RESET}"
                )
                for extra in lines[1:]:
                    print(f"{ui.DIM}{prefix}{extra}{ui.RESET}")
            ui._print_option(0, "Не использовать ничего", ui.term_width())

            raw = ui.ask(f"{ui.YELLOW}> {ui.RESET}").strip()
            if raw == "0":
                return
            if not raw.isdigit() or not (1 <= int(raw) <= len(player.inventory)):
                print(f"{ui.RED}{ui.wrap('Нет такого предмета.')}{ui.RESET}")
                continue
            idx = int(raw) - 1
            self.use_item(idx)
            if player.finished:
                return
            return

    def use_item(self, index: int, *, in_combat: bool = False) -> None:
        assert self.player is not None
        player = self.player
        item = player.inventory[index]
        if in_combat and not item.usable_in_combat:
            print(f"{ui.RED}{item.name} в бою бесполезен.{ui.RESET}")
            return

        messages = item_mod.apply_item_effect(player, item)
        print()
        for msg in item_mod.fit_messages(messages, ui.term_width()):
            print(msg)

        if item.consumable:
            player.inventory.pop(index)
            print(f"{ui.DIM}{ui.wrap(f'  Предмет израсходован: {item.name}')}{ui.RESET}")
        else:
            print(f"{ui.DIM}{ui.wrap(f'  {item.name} остаётся у тебя.')}{ui.RESET}")

        player.items_used += 1
        self._grant(ach_mod.check_after_item_use(player))
        self._save()
        ui.pause()

    # ------------------------------------------------------------------
    # Бой с боссом
    # ------------------------------------------------------------------
    def combat(self, encounter: Encounter, scene: Scene | None = None) -> None:
        assert self.player is not None
        player = self.player

        enemy_hp = encounter.enemy_hp
        enemy_max = encounter.enemy_hp
        print(f"\n{ui.BRIGHT_RED}{ui.BOLD}⚔  БОЙ: {encounter.enemy_name}!{ui.RESET}")
        print(ui.wrap(encounter.intro))
        ui.pause()

        round_no = 0
        while enemy_hp > 0 and player.is_alive:
            round_no += 1
            ui.clear_screen()
            print(
                f"{ui.BOLD}{ui.BRIGHT_RED}⚔  {encounter.enemy_name}{ui.RESET}\n"
                f"{ui.RED}HP {max(enemy_hp, 0)}/{enemy_max}{ui.RESET}   "
                f"{ui.DIM}раунд {round_no}{ui.RESET}"
            )
            ui.show_player_panel(player)

            options = [
                "Атаковать",
                "Атаковать изо всех сил (рискованно, но больнее)",
                "Использовать предмет",
                "Крикнуть что-нибудь эффектное",
            ]
            idx = ui.menu("Твой ход", options)

            if idx == 2:
                self.use_inventory_menu()
                if player.finished or not player.is_alive:
                    break
                continue
            if idx == 3:
                # Крик — бесплатное действие без броска, но с риском.
                if random.random() < 0.5:
                    shout = random.choice(
                        ['КУКАРЕКУ!', 'ЗА СЫР!', 'Я — ГЕРОЙ, А ТЫ — СУП!', 'ТИШИНА!']
                    )
                    print(f"\n{ui.BRIGHT_YELLOW}{ui.wrap(f'«{shout}»')}{ui.RESET}")
                    print(f"{ui.GREEN}{ui.wrap('Король растерялся и пропускает ход.')}{ui.RESET}")
                else:
                    print(f"\n{ui.DIM}{ui.wrap('Твой крик утонул в спорах. Ничего не произошло.')}{ui.RESET}")
                ui.pause()
                continue

            risky = idx == 1
            stat = encounter.attack_stat
            modifier = player.modifier(stat)
            bonus = int(player.flags.pop("next_roll_bonus", 0))
            if player.flags.get("prepared"):
                bonus += 2
                player.flags.pop("prepared", None)
            rare_bonus = int(player.flags.pop("damage_boost", 0))
            attack_label = "Сокрушительная атака" if risky else f"Атака: {encounter.enemy_name}"
            self.prepare_roll(attack_label, stat, bonus,
                              extra=f"Бонус к урону: {rare_bonus:+d}" if rare_bonus else "")
            print(ui.wrap(self.difficulty_line()))
            result = roll_d21(
                modifier=modifier + bonus + self.difficulty().roll_modifier,
                stat_name=stat,
                reason=("Сокрушительная атака" if risky else "Атака по Грибному Королю"),
                compact=ui.term_height() < 34,
            )
            player.rolls_history.append(result.total)

            damage = self.compute_damage(result, risky) + rare_bonus
            if result.is_success():
                player.flags["success_streak"] = int(player.flags.get("success_streak", 0)) + 1
            else:
                player.flags["success_streak"] = 0
            self._grant(ach_mod.check_after_roll(player, result.outcome))

            if damage > 0:
                enemy_hp -= damage
                msg = (
                    f"Ты наносишь {damage} урона!\n"
                    f"У {encounter.enemy_name}: {max(enemy_hp, 0)}/{enemy_max}"
                )
                print(f"\n{ui.BRIGHT_GREEN}{ui.BOLD}{ui.wrap(msg)}{ui.RESET}")
            else:
                print(f"\n{ui.DIM}{ui.wrap('Твой удар не достигает цели.')}{ui.RESET}")

            if enemy_hp <= 0:
                break

            # Ответный удар: только если игрок провалил бросок.
            if result.is_fail():
                dmg = encounter.enemy_damage
                if result.is_crit_fail():
                    dmg *= 2
                player.hp -= dmg
                player.clamp()
                print(
                    f"{ui.RED}"
                    + ui.wrap(
                        f"{encounter.enemy_name} бьёт в ответ: -{dmg} HP "
                        f"(у тебя {player.hp}/{player.max_hp})."
                    )
                    + ui.RESET
                )
            else:
                print(f"{ui.DIM}{ui.wrap('Ты уходишь от ответного удара.')}{ui.RESET}")

            self._save()
            ui.pause()

        if enemy_hp > 0 and not player.is_alive:
            print(f"\n{ui.BRIGHT_RED}{ui.BOLD}{ui.wrap('Ты проигрываешь бой...')}{ui.RESET}")
            ui.pause()
            self.finish(encounter.defeat_ending or "death_mushroom", scene=scene)
            return

        # Победа над боссом.
        player.flags["mushroom_king_defeated"] = True
        self._save()
        ui.clear_screen()
        print(
            f"{ui.BRIGHT_GREEN}{ui.BOLD}"
            f"{ui.wrap(f'🏆 {encounter.enemy_name} ПОВЕРЖЕН!')}{ui.RESET}\n"
        )
        print(ui.wrap(
            "Корона со звоном катится по полу. Грибной Король оседает на "
            "трон и жалобно шелестит: «Ну и ладно. Ну и забирай свой сыр»."
        ))

        # Ветка милосердия: если герой по пути узнал короля поближе.
        if player.flags.get("mercy_route") or player.flags.get("boss_softened"):
            print(f"\n{ui.BOLD}{ui.wrap('Король смотрит на тебя снизу вверх.')}{ui.RESET}")
            if ui.confirm("Пощадить Грибного Короля?", default=True):
                player.flags["mercy_route"] = True
                print(ui.wrap("Король благодарит тебя и помогает найти следующую дорогу."))

        ui.pause()
        self._goto(encounter.victory_scene or "victory", scene)

    @staticmethod
    def compute_damage(result: RollResult, risky: bool = False) -> int:
        from game.dice import (
            OUTCOME_CRIT_FAIL,
            OUTCOME_CRIT_SUCCESS,
            OUTCOME_FAIL,
            OUTCOME_GOOD_SUCCESS,
            OUTCOME_SUCCESS,
        )

        base = {
            OUTCOME_CRIT_FAIL: 0,
            OUTCOME_FAIL: 1,
            OUTCOME_SUCCESS: 3,
            OUTCOME_GOOD_SUCCESS: 5,
            OUTCOME_CRIT_SUCCESS: 8,
        }
        dmg = base.get(result.outcome, 3)
        if risky:
            dmg = int(dmg * 1.5) + (1 if dmg and risky else 0)
        return dmg

    # ------------------------------------------------------------------
    # Финал
    # ------------------------------------------------------------------
    def finish(self, ending_code: str, *, scene: Scene | None = None) -> None:
        assert self.player is not None
        player = self.player
        if player.finished:
            return

        # Мировое решение и накопленные десять личных решений вместе
        # определяют персональную развязку каждого персонажа.
        world_codes = {"victory_mirror": "mirror", "victory_twilight": "twilight", "ending_shadow": "shadow"}
        story = PERSONAL_STORIES.get(player.character.id)
        if ending_code in world_codes and story is not None:
            together = sum(player.flags.get(f"personal_branch_{i}") == "together" for i in range(10))
            path = "together" if together >= 5 else "alone"
            ending_code = f"victory_personal_{player.character.id}_{world_codes[ending_code]}_{path}"
        ending: Ending = get_ending(ending_code)
        player.finished = True
        checkpoints.delete(self._checkpoint_path)
        player.ending = ending.code
        if not ending.victory and ending.code.startswith("death"):
            player.is_alive = False

        self._journal(f"Финал — {ending.title}. {ending.text}")
        ui.clear_screen()
        ui.show_ending(player, ending.title, ending.text)

        self._grant(ach_mod.check_on_finish(player, victory=ending.victory))
        self._save()

        print()
        if self.db_ready and player.player_id:
            rows = self._db_call("list_achievements", player.player_id) or []
            ui.list_achievements_block(rows)
        else:
            print(f"\n{ui.BOLD}🏆 Ачивки этой партии:{ui.RESET}")
            for code in player.achievements:
                a = ach_mod.get_achievement(code)
                for idx, line in enumerate(
                    tu.hanging(a.title, a.description, ui.term_width() - 6, indent=0)
                ):
                    print(f"  • {ui.BRIGHT_YELLOW}{line}{ui.RESET}" if idx == 0
                          else f"      {ui.DIM}{line}{ui.RESET}")

        ui.pause("Нажми Enter, чтобы вернуться в меню...")

    # ------------------------------------------------------------------
    # Персистентность и ачивки
    # ------------------------------------------------------------------
    def _save(self) -> None:
        if self.player is None:
            return
        self._db_call("save_player", self.player)

    def log_action(self, scene: Scene, action: Action, result: RollResult) -> None:
        assert self.player is not None
        player = self.player
        if player.player_id is None:
            return
        self._db_call(
            "log_action",
            player_id=player.player_id,
            step=scene.step,
            scene_id=scene.id,
            action_text=action.label,
            roll_raw=result.raw,
            roll_modifier=result.modifier,
            roll_total=result.total,
            outcome=result.outcome,
            hp_after=player.hp,
            mana_after=player.mana,
        )

    def _grant(self, unlocked: list[ach_mod.AchievementDef]) -> None:
        for a in unlocked:
            ui.show_achievement(a.title, a.description)
            if self.player and self.player.player_id:
                self._db_call(
                    "unlock_achievement",
                    self.player.player_id,
                    a.code,
                    a.title,
                    a.description,
                )


# ---------------------------------------------------------------------------
# Мелочи
# ---------------------------------------------------------------------------
def item_mod_item_copy(item: Item) -> Item:
    return Item(
        id=item.id,
        name=item.name,
        description=item.description,
        effect=item.effect,
        value=item.value,
        usable_in_combat=item.usable_in_combat,
        consumable=item.consumable,
    )


def _fmt_mod(value: int) -> str:
    return f"+{value}" if value >= 0 else str(value)


def main(
    *,
    use_db: bool = True,
    theme: str | None = None,
    autostart: bool | None = None,
) -> int:
    if theme:
        theme_mod.apply(theme)
    if autostart is None:
        autostart = os.getenv("DND_AUTOSTART", "").strip().lower() in ("1", "true", "yes", "да")
    game = Game(use_db=use_db)
    try:
        game.run(autostart=autostart)
    except (KeyboardInterrupt, EOFError):
        print(f"\n{ui.YELLOW}\nИгра прервана. Подземелье подождёт.{ui.RESET}")
    finally:
        game._close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
