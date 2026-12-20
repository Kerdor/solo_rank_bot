from types import SimpleNamespace

from inventory.parser import parse_inventory_page
from telegram.buttons import find_button


def test_material_stack_quantity_is_parsed_separately_from_name():
    page = parse_inventory_page(
        "Инвентарь Системы\n"
        "Категория: Материалы\n"
        "Всего предметов: 13\n"
        "Страница: 1/3\n"
        "1. ⚪ [E] Грязная вода x4 [Ур. 1+]\n"
        "2. ⚪ [E] Осколок кристалла маны x30 [Ур. 1+]\n"
    )

    assert page.page == 1
    assert page.pages == 3
    assert page.total_items == 13
    assert [(item.name, item.quantity) for item in page.items] == [
        ("Грязная вода", 4),
        ("Осколок кристалла маны", 30),
    ]


def test_item_without_stack_quantity_has_none_quantity():
    page = parse_inventory_page(
        "Инвентарь Системы\n"
        "Всего предметов: 1\n"
        "Страница: 1/1\n"
        "1. ⚪ [E] Грубая кожа кобольда [Ур. 1+]\n"
    )

    assert page.items[0].name == "Грубая кожа кобольда"
    assert page.items[0].quantity is None


def test_find_button_supports_emoji_only_pagination_label():
    button = SimpleNamespace(text="➡️")
    message = SimpleNamespace(buttons=[[button]])

    assert find_button(message, "➡️") is button
