"""Типизированная модель текущего состояния персонажа.

None означает «данные не получены/не распознаны», а не нулевое значение.
Это важно для безопасного планирования действий.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(slots=True)
class Vitals:
    hp_current: int | None = None
    hp_max: int | None = None
    energy_current: int | None = None
    energy_max: int | None = None

    @property
    def hp_percent(self) -> float | None:
        if self.hp_current is None or not self.hp_max:
            return None
        return self.hp_current / self.hp_max * 100

    @property
    def energy_percent(self) -> float | None:
        if self.energy_current is None or not self.energy_max:
            return None
        return self.energy_current / self.energy_max * 100


@dataclass(slots=True)
class Progression:
    level: int | None = None
    rank: str | None = None
    class_name: str | None = None
    xp_current: int | None = None
    xp_required: int | None = None
    gold: int | None = None


@dataclass(slots=True)
class InventoryOverview:
    """Сводка количества предметов; None у категории означает, что её не считали."""

    weapons: int | None = None
    armor: int | None = None
    accessories: int | None = None
    consumables: int | None = None
    materials: int | None = None
    equipped: int | None = None


@dataclass(slots=True)
class GameState:
    account: str
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    source_message_id: int | None = None
    power: int | None = None
    vitals: Vitals = field(default_factory=Vitals)
    progression: Progression = field(default_factory=Progression)
    inventory: InventoryOverview | None = None
    attributes: dict[str, int] | None = None

    @property
    def is_profile_observed(self) -> bool:
        return any((
            self.power is not None,
            self.vitals.hp_current is not None,
            self.vitals.energy_current is not None,
            self.progression.level is not None,
            self.progression.xp_current is not None,
            self.progression.gold is not None,
        ))
