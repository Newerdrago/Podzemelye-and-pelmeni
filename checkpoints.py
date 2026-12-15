"""Безопасные контрольные точки партии: JSON, без исполнения кода."""
from __future__ import annotations
import json
import os
import tempfile
from pathlib import Path
from game.characters import get_character
from game.models import Item, PlayerState
from game.story import SCENES


def read(path: str | None):
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('version') != 1 or data['scene'] not in SCENES:
            return None
        p = data['player']
        char = get_character(p['character_id'])
        hero = PlayerState(player_id=None, name=p['name'], character=char,
                           hp=p['hp'], max_hp=p['max_hp'], mana=p['mana'],
                           max_mana=p['max_mana'], luck=p['luck'],
                           inventory=[Item.from_dict(i) for i in p['inventory']],
                           flags=p['flags'], current_step=p['current_step'],
                           is_alive=p['is_alive'], finished=p['finished'],
                           ending=p['ending'], achievements=set(p['achievements']),
                           rolls_history=p['rolls_history'], items_used=p['items_used'],
                           journal=p['journal'])
        if hero.finished or not hero.is_alive:
            return None
        return hero, data['scene'], set(data['interludes_seen'])
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def write(path: str | None, player: PlayerState, scene: str, seen: set[int]) -> None:
    if not path or player.finished or not player.is_alive:
        return
    record = {'version': 1, 'scene': scene, 'interludes_seen': sorted(seen), 'player': {
        'character_id': player.character.id, 'name': player.name, 'hp': player.hp,
        'max_hp': player.max_hp, 'mana': player.mana, 'max_mana': player.max_mana,
        'luck': player.luck, 'inventory': player.inventory_to_dicts(), 'flags': player.flags,
        'current_step': player.current_step, 'is_alive': player.is_alive,
        'finished': player.finished, 'ending': player.ending,
        'achievements': sorted(player.achievements), 'rolls_history': player.rolls_history,
        'items_used': player.items_used, 'journal': player.journal,
    }}
    target = Path(path)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent,
                                         prefix='.checkpoint-', delete=False) as out:
            name = out.name
            json.dump(record, out, ensure_ascii=False)
        os.replace(name, target)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def delete(path: str | None) -> None:
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
