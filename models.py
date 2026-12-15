"""Core data models for the game."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Потолок удачи: (20 - 5) // 2 = +7 — максимум, который может дать удача.
MAX_LUCK = 20


@dataclass
class Item:
    id: str
    name: str
    description: str
    # effect is interpreted by the engine: heal_hp, heal_mana, buff_luck,
    # bonus_roll, damage_boost, revive, etc.
    effect: str
    value: int = 0
    usable_in_combat: bool = True
    consumable: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "effect": self.effect,
            "value": self.value,
            "usable_in_combat": self.usable_in_combat,
            "consumable": self.consumable,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Item":
        return cls(
            id=data["id"],
            name=data["name"],
            description=data.get("description", ""),
            effect=data.get("effect", ""),
            value=int(data.get("value", 0)),
            usable_in_combat=bool(data.get("usable_in_combat", True)),
            consumable=bool(data.get("consumable", True)),
        )


@dataclass
class CharacterTemplate:
    id: str
    name: str
    tagline: str
    description: str
    base_hp: int
    base_mana: int
    base_luck: int
    base_inventory: list[Item] = field(default_factory=list)
    # Which stat gets a small narrative/role bonus (for flavor)
    main_stat: str = "luck"


@dataclass
class PlayerState:
    player_id: int | None
    name: str
    character: CharacterTemplate
    hp: int
    max_hp: int
    mana: int
    max_mana: int
    luck: int
    inventory: list[Item] = field(default_factory=list)
    flags: dict[str, Any] = field(default_factory=dict)
    current_step: int = 1
    is_alive: bool = True
    finished: bool = False
    ending: str | None = None
    achievements: set[str] = field(default_factory=set)
    rolls_history: list[int] = field(default_factory=list)
    items_used: int = 0
    journal: list[str] = field(default_factory=list)

    def stat(self, name: str) -> int:
        name = name.lower()
        if name == "hp":
            return self.hp
        if name == "mana":
            return self.mana
        if name == "luck":
            return self.luck
        raise KeyError(f"Unknown stat: {name}")

    def modifier(self, stat_name: str) -> int:
        """Automatic D&D-style modifier derived from a stat.

        Formula: (stat - 5) // 2
        Examples: stat 4 -> -1, stat 5 -> 0, stat 7 -> +1, stat 10 -> +2, stat 12 -> +3.
        """
        return (self.stat(stat_name) - 5) // 2

    def clamp(self) -> None:
        """Держим характеристики в разумных пределах.

        HP и мана не могут превышать максимум, удача ограничена сверху,
        чтобы автоматический модификатор не улетал в бесконечность.
        """
        self.hp = max(0, min(self.hp, self.max_hp))
        self.mana = max(0, min(self.mana, self.max_mana))
        self.luck = max(0, min(self.luck, MAX_LUCK))
        if self.hp <= 0:
            self.is_alive = False

    def inventory_to_dicts(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self.inventory]
