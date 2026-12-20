from types import SimpleNamespace

import pytest

from economy.material_transfer import _is_completed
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


@pytest.mark.asyncio
async def test_list_category_all_reads_every_page_and_keeps_page_indexes():
    first = _page(1, 2, "1. ⚪ [E] Грязная вода x4 [Ур. 1+]")
    second = _page(2, 2, "1. ⚪ [E] Костяная крошка x42 [Ур. 1+]")
    chat = FakeChat(second)

    result = await InventoryManager(chat).list_category_all(first)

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
