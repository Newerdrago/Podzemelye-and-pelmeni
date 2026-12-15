"""Inventory helpers and item effect application."""

from __future__ import annotations

from copy import deepcopy

from game import textutil as tu
from game.models import Item, PlayerState


def find_item_index(player: PlayerState, item_id: str) -> int | None:
    for i, item in enumerate(player.inventory):
        if item.id == item_id:
            return i
    return None


def add_item(player: PlayerState, item: Item) -> None:
    player.inventory.append(deepcopy(item))


def remove_item(player: PlayerState, index: int) -> Item:
    return player.inventory.pop(index)


def apply_item_effect(player: PlayerState, item: Item) -> list[str]:
    """Apply an item's effect to the player. Returns human-readable messages."""
    messages: list[str] = []

    if item.effect == "heal_hp":
        before = player.hp
        player.hp = min(player.max_hp, player.hp + item.value)
        healed = player.hp - before
        messages.append(f"❤️  HP восстановлено: +{healed} (сейчас {player.hp}/{player.max_hp})")

    elif item.effect == "heal_mana":
        before = player.mana
        player.mana = player.mana + item.value
        gained = player.mana - before
        messages.append(f"🔮 Мана восстановлена: +{gained} (сейчас {player.mana}/{player.max_mana})")

    elif item.effect == "bonus_roll":
        current = int(player.flags.get("next_roll_bonus", 0))
        player.flags["next_roll_bonus"] = current + item.value
        messages.append(
            f"🎯 Следующий бросок получит бонус +{item.value} "
            f"(суммарный бонус: +{player.flags['next_roll_bonus']})."
        )

    elif item.effect == "damage_boost":
        current = int(player.flags.get("damage_boost", 0))
        player.flags["damage_boost"] = current + item.value
        messages.append(
            f"⚔️  Боевой бонус +{item.value} к урону/результату атаки "
            f"(суммарно: +{player.flags['damage_boost']})."
        )

    elif item.effect == "luck_buff":
        before = player.luck
        player.luck += item.value
        # Track temporary buff so we can optionally show it; we keep it simple
        # and make it permanent for the run (a small reward).
        messages.append(
            f"🍀 Удача выросла: {before} -> {player.luck} (+{item.value} на эту партию)."
        )

    elif item.effect == "revive":
        # If used while alive, acts as a strong heal. If at 0 in a special case,
        # engine can handle differently; keep simple.
        before = player.hp
        player.hp = min(player.max_hp, max(player.hp, 0) + item.value)
        healed = player.hp - before
        messages.append(f"✨ Чудо! Восстановлено {healed} HP (сейчас {player.hp}/{player.max_hp}).")

    else:
        messages.append(f"Предмет использован, но эффект '{item.effect}' неизвестен. Ничего не произошло.")

    player.clamp()
    return messages


def fit_messages(messages: list[str], width: int | None = None) -> list[str]:
    """Переносит сообщения об эффектах под ширину окна."""
    width = width or tu.screen_width()
    out: list[str] = []
    for message in messages:
        out.extend(tu.wrap(message, width, indent="  ").splitlines())
    return out


def format_inventory(player: PlayerState) -> str:
    if not player.inventory:
        return "  (пусто)"
    lines = []
    for idx, item in enumerate(player.inventory, start=1):
        lines.append(f"  {idx}. {item.name} — {item.description}")
    return "\n".join(lines)
