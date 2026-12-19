"""Тесты парсера универсального инвентаря."""

import asyncio
from types import SimpleNamespace

import pytest

from inventory.manager import InventoryError, InventoryManager
from inventory.models import InventoryCategory
from inventory.parser import (
    category_button_labels,
    is_inventory_home,
    is_inventory_list,
    is_item_card,
    parse_inventory_page,
    parse_item_card,
)


LIST_TEXT = """🎒 Инвентарь Системы
📂 Категория: Оружие
📦 Всего предметов: 3 | 📄 Страница: 1 / 1
1. 🟢 [E] ⚔️ Отравленный нож | GS 6 [Ур. 1+]
2. 🟢 [E] ⚔️ Отравленный нож | экипировано | GS 6 [Ур. 1+]
3. ⚪ [E] ⚔️ Ржавый кинжал | GS 2 [Ур. 1+]"""


def make_card(name, item_id, equipped):
    status = "Экипировано" if equipped else "Доступен"
    action = "👕 Снять" if equipped else "Экипировать"
    callback = f"inv:{'u' if equipped else 'e'}:7dac31419363:{item_id}::".encode()
    button = SimpleNamespace(text=action, button=SimpleNamespace(data=callback))
    return SimpleNamespace(
        id=100,
        raw_text=f"{name}\nТип: Оружие\nСтатус: {status}",
        buttons=[[button]],
    )


class FakeChat:
    def __init__(self, response):
        self.response = response
        self.clicked = []

    async def click(self, message, label):
        self.clicked.append((message, label))
        return True

    async def wait(self, pred=None, **kwargs):
        return self.response if pred is None or pred(self.response) else None


def test_parse_inventory_page_keeps_duplicate_items_separate():
    page = parse_inventory_page(LIST_TEXT)

    assert page.category == "Оружие"
    assert page.total_items == 3
    assert (page.page, page.pages) == (1, 1)
    assert [item.name for item in page.items] == [
        "Отравленный нож", "Отравленный нож", "Ржавый кинжал"
    ]
    assert [item.index for item in page.items] == [1, 2, 3]
    assert [item.equipped for item in page.items] == [False, True, False]
    assert page.items[0].power == 6
    assert page.items[2].power == 2


def test_category_aliases_are_shared_for_all_equipment_slots():
    assert category_button_labels(InventoryCategory.WEAPON) == ("Оружие",)
    assert category_button_labels(InventoryCategory.ARMOR) == ("Броня",)
    assert category_button_labels(InventoryCategory.ACCESSORY) == ("Акс.", "Аксессуары")


def test_parse_item_card_and_uuid_from_callback():
    callback = (
        b"inv:e:3de46a2c3a0d:9aef014b-5536-45ef-80a6-1fa3705c7560::"
    )
    button = SimpleNamespace(
        text="Экипировать",
        button=SimpleNamespace(data=callback),
    )
    msg = SimpleNamespace(
        raw_text="""Отравленный нож
🔵 Редкость: необычный | ⚔️ Тип: Оружие
💠 Ранг: E | 📈 Требуемый уровень: 1+
🟢 Статус: Доступен

📊 Бонусы характеристик:
Сила +1 | Ловкость +2

⚒ Заточка: +0 | Мощность: 6 → 6 (+0%)
⚙️ Прочность: 100 / 100
💰 Продажа Системе: 80g""",
        buttons=[[button]],
    )

    card = parse_item_card(msg)

    assert card.name == "Отравленный нож"
    assert card.rarity == "необычный"
    assert card.item_type == "Оружие"
    assert card.rank == "E"
    assert card.equipped is False
    assert card.item_id == "9aef014b-5536-45ef-80a6-1fa3705c7560"
    assert card.stats.bonuses == {"Сила": 1, "Ловкость": 2}
    assert card.stats.power_before == 6
    assert card.stats.power_after == 6
    assert card.stats.durability_current == 100
    assert card.stats.durability_max == 100
    assert card.stats.sell_value == 80
    assert card.actions == ("Экипировать",)


def test_inventory_and_card_screen_detection():
    listing = SimpleNamespace(raw_text=LIST_TEXT)
    card = SimpleNamespace(raw_text="Предмет\nТип: Оружие\nСтатус: Доступен")
    assert is_inventory_list(listing)
    assert not is_item_card(listing)
    assert is_item_card(card)


HOME_TEXT = """🎒 Инвентарь Системы
➖➖➖➖➖➖➖➖➖➖
📊 Сводка хранилища:
⚔️ Оружие: 1 | 🛡 Броня: 1
💍 Акс.: 0 | 🧪 Расходники: 2
🧩 Материалы: 6 | ✅ Экипировано: 1
⭐ Избранное: 0

🆕 Последние поступления:
1. 🟢 [E] Ядовитая железа x2 [Ур. 1+]
2. 🔵 [E] Большой энергетический кристалл x2 [Ур. 1+]
3. 🟣 [E] 🛡 Оплот Голема | GS 20 [Ур. 5+]
💡 Выберите категорию ниже для управления предметами."""


def test_inventory_home_and_category_list_are_distinct():
    home = SimpleNamespace(raw_text=HOME_TEXT)
    listing = SimpleNamespace(raw_text=LIST_TEXT)

    assert is_inventory_home(home)
    assert not is_inventory_list(home)
    assert is_inventory_list(listing)
    assert not is_inventory_home(listing)


def test_equip_uses_live_button_and_verifies_updated_card():
    item_id = "9aef014b-5536-45ef-80a6-1fa3705c7560"
    original = make_card("Отравленный нож", item_id, False)
    updated = make_card("Отравленный нож", item_id, True)
    chat = FakeChat(updated)

    result = asyncio.run(InventoryManager(chat).set_equipped(original, True))

    assert result is updated
    assert chat.clicked == [(original, "Экипировать")]


def test_unequip_uses_live_button_and_verifies_updated_card():
    item_id = "9aef014b-5536-45ef-80a6-1fa3705c7560"
    original = make_card("Отравленный нож", item_id, True)
    updated = make_card("Отравленный нож", item_id, False)
    chat = FakeChat(updated)

    result = asyncio.run(InventoryManager(chat).set_equipped(original, False))

    assert result is updated
    assert chat.clicked == [(original, "👕 Снять")]


def test_equip_rejects_card_without_item_id():
    card = SimpleNamespace(
        id=100,
        raw_text="Отравленный нож\nТип: Оружие\nСтатус: Доступен",
        buttons=[],
    )
    chat = FakeChat(card)

    with pytest.raises(InventoryError, match="ID предмета"):
        asyncio.run(InventoryManager(chat).set_equipped(card, True))

    assert chat.clicked == []


def make_pn_card(name, equipped):
    status = "Экипировано" if equipped else "Доступен"
    action = "👕 Снять" if equipped else "Экипировать"
    callback = b"pn:opaque-button-token"
    button = SimpleNamespace(text=action, button=SimpleNamespace(data=callback))
    return SimpleNamespace(
        id=200,
        raw_text=f"{name}\nТип: Оружие\nСтатус: {status}",
        buttons=[[button]],
    )


def test_parse_item_card_recognizes_pn_action_token():
    card = parse_item_card(make_pn_card("Ржавый кинжал", True))
    assert card.item_id == "pn:opaque-button-token"
    assert card.equipped is True
    assert card.actions == ("👕 Снять",)


def test_pn_unequip_verifies_same_edited_card_without_comparing_tokens():
    original = make_pn_card("Ржавый кинжал", True)
    updated = make_pn_card("Ржавый кинжал", False)
    chat = FakeChat(updated)

    result = asyncio.run(InventoryManager(chat).set_equipped(original, False))

    assert result is updated
    assert chat.clicked == [(original, "👕 Снять")]


def test_pn_unequip_is_confirmed_by_updated_inventory_list():
    original = make_pn_card("Ржавый кинжал", True)
    listing = SimpleNamespace(raw_text=LIST_TEXT, id=201)
    chat = FakeChat(listing)

    result = asyncio.run(InventoryManager(chat).set_equipped(original, False))

    assert result is listing
    assert chat.clicked == [(original, "👕 Снять")]


def test_pn_equip_is_confirmed_by_equipped_marker_in_updated_list():
    original = make_pn_card("Ржавый кинжал", False)
    equipped_text = LIST_TEXT.replace(
        "Ржавый кинжал | GS 2",
        "Ржавый кинжал | экипировано | GS 2",
    )
    listing = SimpleNamespace(raw_text=equipped_text, id=201)
    chat = FakeChat(listing)

    result = asyncio.run(InventoryManager(chat).set_equipped(original, True))

    assert result is listing
    assert chat.clicked == [(original, "Экипировать")]


def test_pn_list_verification_rejects_duplicate_item_names():
    original = make_pn_card("Отравленный нож", True)
    listing = SimpleNamespace(raw_text=LIST_TEXT, id=201)
    chat = FakeChat(listing)

    with pytest.raises(InventoryError, match="нельзя однозначно"):
        asyncio.run(InventoryManager(chat).set_equipped(original, False))

    assert chat.clicked == [(original, "👕 Снять")]
