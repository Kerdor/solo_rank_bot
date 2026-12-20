import asyncio
from types import SimpleNamespace

from economy.material_transfer import (\n    MaterialTransferError,\n    _first_available_material,\n    _is_completed,\n    _is_trade_material_selection,\n    _parse_trade_material_page,\n)
from inventory.manager import InventoryManager


def _page(number, total, body):
    return SimpleNamespace(
        id=number,
        raw_text=(
            "Инвентарь Системы\n"
            "Категория: Материалы\n"
            f"Всего предметов: {total}\n"
            f"Страница: {number}/2\n"
            f"{body}\n"
        ),
    )


class FakeChat:
    def __init__(self, second_page):
        self.second_page = second_page
        self.clicked = []

    async def click(self, message, label):
        self.clicked.append((message.id, label))
        return label == "➡️"

    async def wait(self, predicate, **kwargs):
        assert predicate(self.second_page)
        return self.second_page


def test_list_category_all_reads_every_page_and_keeps_page_indexes():
    first = _page(1, 2, "1. ⚪ [E] Грязная вода x4 [Ур. 1+]")
    second = _page(2, 2, "1. ⚪ [E] Костяная крошка x42 [Ур. 1+]")
    chat = FakeChat(second)

    result = asyncio.run(InventoryManager(chat).list_category_all(first))

    assert [(page, item.name, item.quantity) for page, item in result] == [
        (1, "Грязная вода", 4),
        (2, "Костяная крошка", 42),
    ]
    assert chat.clicked == [(1, "➡️")]


def test_completed_trade_confirmation_is_recognized():
    message = SimpleNamespace(raw_text="Статус: completed\nСделка #123")
    assert _is_completed(message)


def test_unconfirmed_trade_message_is_not_treated_as_completed():
    message = SimpleNamespace(raw_text="Предложение отправлено, ожидается принятие")
    assert not _is_completed(message)



def test_transfer_test_limit_stops_after_one_material():
    from economy.material_transfer import MaterialTransferService

    service = MaterialTransferService.__new__(MaterialTransferService)
    item = SimpleNamespace(name="Грязная вода", quantity=4, index=1)
    donor = SimpleNamespace()
    transferred = []

    async def materials(_donor):
        return [(1, item), (1, SimpleNamespace(
            name="Костяная крошка", quantity=42, index=2
        ))]

    async def transfer_one(donor_name, _donor, item_name, quantity):
        transferred.append((donor_name, item_name, quantity))

    service._materials = materials
    service._transfer_one = transfer_one

    count = asyncio.run(
        service._transfer_all_from("anya", donor, max_items=1)
    )

    assert count == 1
    assert transferred == [("anya", "Грязная вода", 4)]



def test_trade_material_page_parser_reads_real_trade_screen_format():
    message = SimpleNamespace(raw_text=(
        "🤝 Сделка #f2574bd2: Выбор предмета\n"
        "📂 Категория: 🧩 Материалы\n"
        "📄 Страница: 1 / 4\n"
        "1. **Коготь земноводного** [Ранг: E]\n"
        "🔵 Редкий | 📦 В наличии: 1 шт. | ⚒️ +0 | GS 0\n"
        "2. **Кровь сектанта** [Ранг: E]\n"
        "🟣 Эпический | 📦 В наличии: 2 шт. | ⚒️ +0 | GS 0\n"
    ))

    assert _is_trade_material_selection(message)
    parsed = _parse_trade_material_page(message.raw_text)
    assert parsed == {
        "page": 1,
        "pages": 4,
        "items": [
            {"index": 1, "name": "Коготь земноводного", "quantity": 1},
            {"index": 2, "name": "Кровь сектанта", "quantity": 2},
        ],
    }



def test_first_available_material_uses_trade_page_order_and_skips_empty_stacks():
    page = {
        "items": [
            {"index": 1, "name": "Пустой предмет", "quantity": 0},
            {"index": 2, "name": "Первый доступный", "quantity": 3},
            {"index": 3, "name": "Следующий", "quantity": 8},
        ]
    }

    assert _first_available_material(page) == {
        "index": 2, "name": "Первый доступный", "quantity": 3
    }


def test_first_available_material_fails_closed_when_quantity_is_unknown():
    page = {"items": [{"index": 1, "name": "Неизвестный", "quantity": None}]}

    try:
        _first_available_material(page)
    except MaterialTransferError as exc:
        assert "Неизвестный" in str(exc)
    else:
        raise AssertionError("Ожидалась ошибка при неизвестном количестве")
