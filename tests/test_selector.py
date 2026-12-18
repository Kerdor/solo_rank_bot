from dungeon.selector import choose_difficulty, choose_dungeon, is_safe
from parsers.dungeon import parse_dungeons
from telegram.buttons import find_button
from tests import samples as s
from tests.fakes import Msg

ENTRIES = parse_dungeons(s.RADAR)
LEVELS = {"Обычная": 636, "Сложная": 858, "Кошмар": 1112}


def test_gate_max_safe():
    assert choose_dungeon(ENTRIES, 836)["idx"] == 1          # DEF 770
    assert choose_dungeon(ENTRIES, 700)["idx"] == 2          # DEF 635
    assert choose_dungeon(ENTRIES, 300) is None


def test_gate_equal_power_is_not_safe():
    assert not is_safe(770, 770)
    assert choose_dungeon(ENTRIES, 770)["idx"] == 2


def test_favorites():
    assert choose_dungeon(ENTRIES, 836, [635])["idx"] == 2
    assert choose_dungeon(ENTRIES, 836, [999, 420])["idx"] == 3
    assert choose_dungeon(ENTRIES, 600, [770])["idx"] == 3   # любимый небезопасен → обычный выбор


def test_difficulty():
    assert choose_difficulty(LEVELS, 836) == "Обычная"
    assert choose_difficulty(LEVELS, 858) == "Сложная"
    assert choose_difficulty(LEVELS, 5000) == "Кошмар"
    assert choose_difficulty(LEVELS, 500) is None
    assert choose_difficulty(LEVELS, None) is None


def test_find_button():
    m = Msg("x", ["Контратака", "Контратаковать", "✅ Войти в истощении", "Войти #1", "Войти #10"])
    assert find_button(m, "Контратаковать").text == "Контратаковать"
    assert find_button(m, "Контратака").text == "Контратака"
    assert find_button(m, "Войти в истощении").text == "✅ Войти в истощении"
    assert find_button(m, "Войти #1").text == "Войти #1"
    assert find_button(m, "Нет такой") is None
