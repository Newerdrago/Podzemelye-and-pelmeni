"""Четыре необязательные находки, общие для всех героев и ветвей."""
from __future__ import annotations

from dataclasses import dataclass
from game.items import add_item, find_item_index
from game.models import Item, PlayerState


@dataclass(frozen=True)
class EasterEgg:
    step: int
    code: str
    option: str
    finding: str


EGGS = (
    EasterEgg(3, 'button', 'Рассмотреть странную пуговицу',
              'Пуговица подмигивает и шепчет: «Первое правило пельменного клуба — не ронять сметану». На обороте светится первая звёздочка.'),
    EasterEgg(6, 'spoon', 'Заглянуть за ложку',
              'За ложкой обнаруживается крошечный плакат: «Грибам тоже нужен выходной». Под ним прячется вторая звёздочка.'),
    EasterEgg(12, 'crumb', 'Изучить подозрительную крошку',
              'Крошка складывается в надпись «Сыр всегда возвращается» и превращается в третью звёздочку.'),
    EasterEgg(22, 'snowflake', 'Поймать необычную снежинку',
              'Снежинка оказывается крошечным пельменем в шапке. Он отдаёт тебе четвёртую звёздочку и исчезает.'),
)
BY_STEP = {egg.step: egg for egg in EGGS}
REWARD = Item('star_dumpling', 'Звёздный пельмень',
              'Редкость! Одноразово даёт +7 к следующему броску d21.',
              'bonus_roll', value=7, usable_in_combat=True, consumable=True)


def available(player: PlayerState, step: int) -> EasterEgg | None:
    egg = BY_STEP.get(step)
    return egg if egg and not player.flags.get('easter_' + egg.code) else None


def discover(player: PlayerState, egg: EasterEgg) -> tuple[int, bool]:
    """Возвращает (число находок, получена ли новая награда)."""
    if egg not in EGGS:
        raise ValueError('Неизвестная пасхалка')
    player.flags['easter_' + egg.code] = True
    count = sum(bool(player.flags.get('easter_' + e.code)) for e in EGGS)
    reward = count == len(EGGS) and not player.flags.get('easter_reward')
    if reward:
        player.flags['easter_reward'] = True
        if find_item_index(player, REWARD.id) is None:
            add_item(player, REWARD)
    return count, reward
