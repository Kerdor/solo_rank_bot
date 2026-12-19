"""Тесты парсера универсального инвентаря."""

from types import SimpleNamespace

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
