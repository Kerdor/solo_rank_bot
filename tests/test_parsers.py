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
    assert r["result"] == "ПОБЕДА"
    assert r["hp"] == (2371, 2830)
    assert r["dungeon_name"] == "Загадочная библиотека"
    assert r["rank"] == "A"
    assert r["loot"] == {}
    assert r["empty_loot"] is False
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



def test_report_parses_loot_and_empty_result():
    report = """📜 Отчёт инстанс-данжа
✅ ПОБЕДА
📍 Пещера мутировавших пауков [E]
📦 Добыча:
• Липкая паутина x4
• Ядовитая железа ×2"""
    parsed = parse_report(report)
    assert parsed["dungeon_name"] == "Пещера мутировавших пауков"
    assert parsed["rank"] == "E"
    assert parsed["loot"] == {"Липкая паутина": 4, "Ядовитая железа": 2}
    assert parsed["empty_loot"] is False

    empty = parse_report("""📜 Отчёт инстанс-данжа
✅ ПОБЕДА
📍 Лагерь Кобольдов-разведчиков [E]
Добыча: ничего ценного""")
    assert empty["loot"] == {}
    assert empty["empty_loot"] is True
