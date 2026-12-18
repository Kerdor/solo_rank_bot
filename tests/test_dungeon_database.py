import json

from dungeon.database import DungeonDatabase


def test_discovery_creates_catalog_without_entering(tmp_path):
    path = tmp_path / "dungeons.json"
    db = DungeonDatabase(path)

    db.discover([{"rank": "E", "name": "Пещера пауков", "def": 42}])

    saved = json.loads(path.read_text(encoding="utf-8"))
    dungeon = saved["dungeons"]["E"]["Пещера пауков"]
    assert dungeon["def"] == 42
    assert dungeon["runs"] == 0
    assert dungeon["loot"] == {}


def test_reports_accumulate_loot_and_empty_runs(tmp_path):
    path = tmp_path / "dungeons.json"
    db = DungeonDatabase(path)
    base = {
        "dungeon_name": "Пещера пауков",
        "rank": "E",
        "result": "ПОБЕДА",
        "empty_loot": False,
        "loot": {"Липкая паутина": 4},
    }

    assert db.record_report(base, "account-1", 10)
    second = {**base, "loot": {"Липкая паутина": 2}}
    assert db.record_report(second, "account-2", 20)
    empty = {**base, "empty_loot": True, "loot": {}}
    assert db.record_report(empty, "account-1", 11)

    dungeon = db.data["dungeons"]["E"]["Пещера пауков"]
    assert dungeon["runs"] == 3
    assert dungeon["victories"] == 3
    assert dungeon["empty_runs"] == 1
    assert dungeon["loot_observations"] == 3
    assert dungeon["loot"]["Липкая паутина"] == {
        "drops": 2,
        "quantity_total": 6,
        "quantity_min": 2,
        "quantity_max": 4,
    }

    reloaded = DungeonDatabase(path)
    assert reloaded.data == db.data


def test_duplicate_report_message_is_not_counted_twice(tmp_path):
    db = DungeonDatabase(tmp_path / "dungeons.json")
    report = {
        "dungeon_name": "Пещера пауков",
        "rank": "E",
        "result": "ПОБЕДА",
        "empty_loot": False,
        "loot": {"Липкая паутина": 4},
    }

    assert db.record_report(report, "account-1", 99)
    assert not db.record_report(report, "account-1", 99)
    assert db.data["dungeons"]["E"]["Пещера пауков"]["runs"] == 1
