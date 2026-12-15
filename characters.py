"""Character templates and base inventories."""

from __future__ import annotations

from copy import deepcopy

from game.models import CharacterTemplate, Item


def _item(
    item_id: str,
    name: str,
    description: str,
    effect: str,
    value: int = 0,
    *,
    usable_in_combat: bool = True,
    consumable: bool = True,
) -> Item:
    return Item(
        id=item_id,
        name=name,
        description=description,
        effect=effect,
        value=value,
        usable_in_combat=usable_in_combat,
        consumable=consumable,
    )


CHARACTERS: list[CharacterTemplate] = [
    CharacterTemplate(
        id="mean_girl",
        name="Вредная деваха",
        tagline="Ядовитая улыбка и ещё более ядовитая помада.",
        description=(
            "Остроумная, дерзкая и опасно обаятельная. Умеет выкручиваться "
            "из неприятностей и бить словом (а иногда и помадой)."
        ),
        base_hp=5,
        base_mana=7,
        base_luck=6,
        main_stat="mana",
        base_inventory=[
            _item(
                "acid_lipstick",
                "Помада-кислота",
                "Наносит 3 урона врагу или помогает в споре. Одноразовая.",
                effect="damage_boost",
                value=3,
            ),
            _item(
                "pocket_mirror",
                "Карманное зеркало",
                "Отражает одну неудачу: даёт +3 к следующему броску.",
                effect="bonus_roll",
                value=3,
            ),
            _item(
                "mana_perfume",
                "Духи концентрации",
                "Восстанавливает 3 маны.",
                effect="heal_mana",
                value=3,
            ),
        ],
    ),
    CharacterTemplate(
        id="forest_boy",
        name="Мальчик из леса",
        tagline="Слышит шёпот листьев и дружит с подозрительными белками.",
        description=(
            "Выращен лесом и немного грибами. Ловкий, находчивый и умеет "
            "договариваться с природой (иногда)."
        ),
        base_hp=6,
        base_mana=6,
        base_luck=6,
        main_stat="luck",
        base_inventory=[
            _item(
                "herbal_tea",
                "Травяной сбор",
                "Восстанавливает 4 HP.",
                effect="heal_hp",
                value=4,
            ),
            _item(
                "forest_whistle",
                "Свисток зверей",
                "Призывает помощь леса: даёт +2 к следующему броску.",
                effect="bonus_roll",
                value=2,
            ),
            _item(
                "acorn_bomb",
                "Жёлудевая бомба",
                "Гремит и сбивает врага с толку: 2 урона.",
                effect="damage_boost",
                value=2,
            ),
        ],
    ),
    CharacterTemplate(
        id="werewolf",
        name="Берволф",
        tagline="Пушистый снаружи, хаотичный внутри.",
        description=(
            "Полуоборотень-полунедоразумение. Силен, живуч и иногда рычит "
            "на собственную тень. Зато в бою страшно полезен."
        ),
        base_hp=9,
        base_mana=3,
        base_luck=4,
        main_stat="hp",
        base_inventory=[
            _item(
                "raw_steak",
                "Сырой стейк",
                "Восстанавливает 5 HP. Не спрашивай, откуда он.",
                effect="heal_hp",
                value=5,
            ),
            _item(
                "moon_stone",
                "Лунный камень",
                "Пробуждает звериную удачу: даёт +3 к следующему броску.",
                effect="bonus_roll",
                value=3,
            ),
            _item(
                "claw_talisman",
                "Коготь-амулет",
                "Усиляет атаку: +4 к урону в боевой сцене.",
                effect="damage_boost",
                value=4,
            ),
        ],
    ),
    CharacterTemplate(
        id="three_bros",
        name="Три качка",
        tagline="Один мозг на троих — зато какой бицепс!",
        description=(
            "Три брата-качка, действующие как один персонаж. Решают проблемы "
            "грудью, плечом и ещё одним плечом. Магия? Не слышали."
        ),
        base_hp=10,
        base_mana=2,
        base_luck=4,
        main_stat="hp",
        base_inventory=[
            _item(
                "protein_shake",
                "Протеиновый коктейль",
                "Восстанавливает 5 HP и боевой дух.",
                effect="heal_hp",
                value=5,
            ),
            _item(
                "dumbbell",
                "Метательная гантеля",
                "Тяжёлый аргумент: 4 урона.",
                effect="damage_boost",
                value=4,
            ),
            _item(
                "gym_tape",
                "Бинты для запястий",
                "Собраться и держаться: даёт +2 к следующему броску.",
                effect="bonus_roll",
                value=2,
            ),
        ],
    ),
    CharacterTemplate(
        id="grandma",
        name="Бабушка",
        tagline="Пирожки, проклятия и вязание судьбы.",
        description=(
            "Добрая на вид бабушка, которая пережила три апокалипсиса и один "
            "ремонт. Знает древнюю магию и печёт смертельно вкусные пирожки."
        ),
        base_hp=4,
        base_mana=8,
        base_luck=6,
        main_stat="mana",
        base_inventory=[
            _item(
                "pirozhok",
                "Пирожок с капустой",
                "Восстанавливает 4 HP. С любовью и хрустящей корочкой.",
                effect="heal_hp",
                value=4,
            ),
            _item(
                "jam_jar",
                "Баночка с вареньем",
                "Сладкая магия: восстанавливает 4 маны.",
                effect="heal_mana",
                value=4,
            ),
            _item(
                "knitting_needles",
                "Вязальные спицы судьбы",
                "Древний артефакт: +3 к следующему броску.",
                effect="bonus_roll",
                value=3,
            ),
        ],
    ),
    CharacterTemplate(
        id="rooster",
        name="Петух",
        tagline="Кукареку — и твоя самооценка тоже.",
        description=(
            "Боевой петух с характером босса финального уровня. Быстрый, "
            "наглый и необъяснимо удачливый. Не спрашивай, как он держит меч."
        ),
        base_hp=5,
        base_mana=4,
        base_luck=9,
        main_stat="luck",
        base_inventory=[
            _item(
                "shiny_grain",
                "Блестящее зёрнышко",
                "Съедаешь и чувствуешь себя везучим: +2 к удаче до конца шага.",
                effect="luck_buff",
                value=2,
            ),
            _item(
                "phoenix_feather",
                "Перо феникса (почти)",
                "Если бы ты упал — мог бы встать. Восстанавливает 4 HP.",
                effect="heal_hp",
                value=4,
            ),
            _item(
                "battle_crow",
                "Боевой крик «КУКАРЕКУ»",
                "Оглушает врага: 2 урона и моральное превосходство.",
                effect="damage_boost",
                value=2,
            ),
        ],
    ),
]


def get_character(character_id: str) -> CharacterTemplate:
    for char in CHARACTERS:
        if char.id == character_id:
            return deepcopy(char)
    raise KeyError(f"Unknown character id: {character_id}")


def list_characters() -> list[CharacterTemplate]:
    return deepcopy(CHARACTERS)
