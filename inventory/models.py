"""Модели данных инвентаря."""

from dataclasses import dataclass, field
from enum import Enum


class InventoryCategory(str, Enum):
    ALL = "all"
    WEAPON = "weapon"
    ARMOR = "armor"
    ACCESSORY = "accessory"
    EQUIPPED = "equipped"
    FAVORITE = "favorite"
    CONSUMABLE = "consumable"
    MATERIAL = "materials"


@dataclass(slots=True)
class InventoryItem:
    index: int
    name: str
    raw_label: str
    rank: str | None = None
    equipped: bool = False
    power: int | None = None
    required_level: str | None = None
    quantity: int | None = None


@dataclass(slots=True)
class ItemStats:
    bonuses: dict[str, int] = field(default_factory=dict)
    enhancement: int | None = None
    power_before: int | None = None
    power_after: int | None = None
    durability_current: int | None = None
    durability_max: int | None = None
    sell_value: int | None = None


@dataclass(slots=True)
class ItemCard:
    name: str
    rarity: str | None = None
    item_type: str | None = None
    rank: str | None = None
    required_level: str | None = None
    equipped: bool | None = None
    item_id: str | None = None
    actions: tuple[str, ...] = ()
    stats: ItemStats = field(default_factory=ItemStats)


@dataclass(slots=True)
class InventoryPage:
    category: str | None
    total_items: int | None
    page: int | None
    pages: int | None
    items: list[InventoryItem] = field(default_factory=list)
