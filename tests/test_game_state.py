from datetime import datetime, timezone

import pytest

from game_state import build_game_state
from game_state.models import GameState, InventoryOverview


def test_builds_state_from_known_profile_fields():
    observed = datetime(2026, 12, 19, tzinfo=timezone.utc)
    state = build_game_state(
        "kerdor",
        "Профиль охотника\nМощь: 938\nHP: 2 810/2 810\n⚡ 184/184",
        observed_at=observed,
        source_message_id=123,
    )

    assert state.account == "kerdor"
    assert state.observed_at == observed
    assert state.source_message_id == 123
    assert state.power == 938
    assert state.vitals.hp_current == 2810
    assert state.vitals.hp_max == 2810
    assert state.vitals.energy_current == 184
    assert state.vitals.energy_max == 184
    assert state.vitals.hp_percent == 100
    assert state.vitals.energy_percent == 100
    assert state.is_profile_observed


def test_unknown_values_are_none_not_zero():
    state = build_game_state("anya", "Профиль охотника")

    assert state.power is None
    assert state.vitals.hp_current is None
    assert state.vitals.hp_max is None
    assert state.vitals.energy_current is None
    assert state.vitals.energy_max is None
    assert state.vitals.hp_percent is None
    assert not state.is_profile_observed


def test_unobserved_domains_are_explicitly_unknown():
    state = build_game_state("lex", "Мощь: 100")

    assert state.progression.level is None
    assert state.progression.gold is None
    assert state.inventory is None
    assert state.attributes is None


def test_inventory_overview_is_ready_for_future_snapshots():
    inventory = InventoryOverview(weapons=3, armor=0, equipped=1)

    assert inventory.weapons == 3
    assert inventory.armor == 0
    assert inventory.materials is None


def test_account_is_required():
    with pytest.raises(ValueError, match="аккаунт"):
        build_game_state(" ", "Мощь: 10")
