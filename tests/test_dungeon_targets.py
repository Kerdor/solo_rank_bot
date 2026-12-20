"""Тесты персональных маршрутов данжей."""

from dungeon.targets import DungeonTargets


def test_targets_are_saved_per_account_and_keep_priority(tmp_path):
    store = DungeonTargets(tmp_path / "targets.json")
    store.add("kerdor", "E", "Пещера мутантов")
    store.add("kerdor", "D", "Заброшенная шахта")
    store.add("anya", "E", "Другая пещера")

    assert [item["name"] for item in store.get("kerdor")["targets"]] == [
        "Пещера мутантов", "Заброшенная шахта"
    ]
    assert store.get("anya")["targets"][0]["name"] == "Другая пещера"

    reloaded = DungeonTargets(tmp_path / "targets.json")
    assert reloaded.get("kerdor")["targets"] == store.get("kerdor")["targets"]


def test_duplicate_target_is_rejected_case_insensitively(tmp_path):
    store = DungeonTargets(tmp_path / "targets.json")

    assert store.add("kerdor", "E", "Пещера мутантов") is True
    assert store.add("kerdor", "e", "  пещера   МУТАНТОВ ") is False
    assert len(store.get("kerdor")["targets"]) == 1


def test_choose_uses_target_priority_and_requires_safe_def(tmp_path):
    store = DungeonTargets(tmp_path / "targets.json")
    store.add("kerdor", "D", "Заброшенная шахта")
    store.add("kerdor", "E", "Пещера мутантов")
    entries = [
        {"idx": 1, "name": "Пещера мутантов", "rank": "E", "def": 20},
        {"idx": 2, "name": "Заброшенная шахта", "rank": "D", "def": 35},
        {"idx": 3, "name": "Лес", "rank": "E", "def": 5},
    ]

    assert store.choose("kerdor", entries, 30) == entries[0]
    assert store.choose("kerdor", entries, 20) is None


def test_rank_wildcard_matches_any_rank(tmp_path):
    store = DungeonTargets(tmp_path / "targets.json")
    store.add("kerdor", "*", "Пещера мутантов")
    entry = {"idx": 1, "name": "Пещера мутантов", "rank": "C", "def": 10}

    assert store.choose("kerdor", [entry], 11) == entry


def test_remove_clear_and_mode(tmp_path):
    store = DungeonTargets(tmp_path / "targets.json")
    store.add("kerdor", "E", "Пещера мутантов")
    store.add("kerdor", "D", "Заброшенная шахта")
    store.set_mode("kerdor", "flex")

    assert store.get("kerdor")["mode"] == "flex"
    assert store.remove("kerdor", 1)["name"] == "Пещера мутантов"
    assert store.clear("kerdor") == 1
    assert store.get("kerdor")["targets"] == []


def test_dungeon_catalog_is_sorted_by_def_ascending():
    from types import SimpleNamespace

    from telegram.chat import GameChat

    chat = object.__new__(GameChat)
    chat.dungeon_db = SimpleNamespace(data={
        "dungeons": {
            "E": {
                "Сильный": {"def": 95},
                "Без DEF": {"def": None},
                "Слабый": {"def": 22},
                "Средний": {"def": 50},
            }
        }
    })

    catalog = chat._dungeon_catalog()

    assert [item["name"] for item in catalog] == [
        "Слабый", "Средний", "Сильный", "Без DEF"
    ]
    assert [item["def"] for item in catalog] == [22, 50, 95, None]
