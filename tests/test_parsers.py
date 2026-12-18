from parsers.dungeon import (parse_difficulties, parse_dungeons, parse_effective_power,
                             parse_eta_minutes)
from parsers.messages import classify
from parsers.profile import parse_energy, parse_hp, parse_power
from parsers.report import parse_report
from tests import samples as s


def test_radar():
    entries = parse_dungeons(s.RADAR)
    assert [(e["idx"], e["def"], e["energy"], e["rank"]) for e in entries] == [
        (1, 770, 38, "A"), (2, 635, 34, "A"), (3, 420, 28, "B")]
    assert entries[0]["name"] == "Обсерватория Чёрного Солнца"
    assert parse_effective_power(s.RADAR) == 836


def test_difficulties():
    assert parse_difficulties(s.DIFFICULTY) == {"Обычная": 636, "Сложная": 858, "Кошмар": 1112}


def test_profile():
    p = s.profile(2830, 2830, 184, 184)
    assert parse_hp(p) == (2830, 2830)
    assert parse_energy(p) == (184, 184)
    assert parse_power(p) == 836
    assert parse_energy(p.replace("⚡ ", "⚡\ufe0f ")) == (184, 184)   # с variation selector


def test_report_and_eta():
    r = parse_report(s.REPORT)
    assert r == {"result": "ПОБЕДА", "hp": (2371, 2830)}
    assert parse_eta_minutes(s.STARTED) == 3


def test_classify():
    assert classify(s.LOW_HP) == "low_hp"
    assert classify("⚠️ Недостаточно энергии и низкое HP.\n\nВы собираетесь войти...") == "low_hp"
    assert classify(s.LOW_ENERGY) == "low_energy"
    assert classify(s.RADAR) == "radar"
    assert classify(s.DIFFICULTY) == "difficulty"
    assert classify(s.STARTED) == "started"
    assert classify(s.REPORT) == "report"
    assert classify("что-то другое") == "unknown"
