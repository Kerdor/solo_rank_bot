import asyncio
from types import SimpleNamespace

from economy.material_transfer import (
    MaterialTransferError,
    _is_completed,
    _is_trade_material_selection,
    _parse_available_quantity,
    MaterialTransferService,
)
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
    donor = SimpleNamespace()
    transferred = []

    async def transfer_one(donor_name, _donor):
        transferred.append(donor_name)
        return True

    service._transfer_one = transfer_one

    count = asyncio.run(
        service._transfer_all_from("anya", donor, max_items=1)
    )

    assert count == 1
    assert transferred == ["anya"]



def test_parse_available_quantity_from_trade_listing():
    assert _parse_available_quantity("📦 В наличии: 3 шт.") == 3


def test_parse_available_quantity_from_quantity_prompt():
    assert _parse_available_quantity("📦 Доступно в инвентаре: 1 шт.") == 1



def test_pending_map_supports_legacy_single_and_multiple_trades():
    legacy = {"pending": {"donor": "anya", "item": "Кровь ящера"}}
    multiple = {
        "pending": {
            "anya": {"donor": "anya", "item": "Кровь ящера"},
            "lex": {"donor": "lex", "item": "Осколок"},
        }
    }

    assert MaterialTransferService._pending_map(legacy) == {
        "anya": legacy["pending"]
    }
    assert MaterialTransferService._pending_map(multiple) == multiple["pending"]


def test_run_once_starts_donor_transfers_concurrently(tmp_path, monkeypatch):
    import economy.material_transfer as transfer_module

    monkeypatch.setattr(
        transfer_module, "STATE_PATH", tmp_path / "material_transfer_state.json"
    )
    service = MaterialTransferService({
        "kerdor": SimpleNamespace(),
        "anya": SimpleNamespace(),
        "lex": SimpleNamespace(),
    })
    started = asyncio.Queue()
    release = asyncio.Event()

    async def fake_transfer(donor_name, donor, *, max_items=None):
        await started.put(donor_name)
        await release.wait()
        return 1

    service._transfer_all_from = fake_transfer

    async def scenario():
        task = asyncio.create_task(
            service.run_once(donor_names=("anya", "lex"))
        )
        names = {await started.get(), await started.get()}
        release.set()
        await task
        return names

    assert asyncio.run(scenario()) == {"anya", "lex"}




def test_primary_acceptor_handles_multiple_incoming_gifts(monkeypatch):
    from economy.material_transfer import MaterialTransferService
    import economy.material_transfer as transfer_module

    class FakePrimary:
        def __init__(self):
            self.messages = asyncio.Queue()
            self.accepted = []
            self.log = SimpleNamespace(info=lambda *args, **kwargs: None)
            self.two_accepted = asyncio.Event()

        async def wait_trade(self, predicate, timeout):
            while True:
                message = await self.messages.get()
                if predicate(message):
                    return message

        async def click(self, message, label):
            self.accepted.append(label)
            if len(self.accepted) == 2:
                self.two_accepted.set()
            return True

    primary = FakePrimary()
    service = MaterialTransferService.__new__(MaterialTransferService)
    service.primary = primary
    monkeypatch.setattr(
        transfer_module,
        "_button",
        lambda message, label: (
            label == "Принять подарок" and message.button.startswith("accept-")
        ),
    )

    async def scenario():
        task = asyncio.create_task(service.accept_incoming_gifts())
        await primary.messages.put(SimpleNamespace(button="accept-anya"))
        await primary.messages.put(SimpleNamespace(button="accept-lex"))
        await asyncio.wait_for(primary.two_accepted.wait(), 1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
    assert primary.accepted == ["Принять подарок", "Принять подарок"]


def test_empty_trade_is_returned_to_deal_and_cancelled():
    from economy.material_transfer import MaterialTransferService

    class FakeDonor:
        def __init__(self):
            self.name = "anya"
            self.log = SimpleNamespace(info=lambda *args, **kwargs: None)
            self.clicked = []

        async def click(self, message, label):
            self.clicked.append(label)
            return True

        async def wait_trade(self, predicate, **kwargs):
            cancel_screen = SimpleNamespace(
                id=2,
                raw_text="Сделка",
                buttons=[[SimpleNamespace(text="❌ Отменить")]],
            )
            assert predicate(cancel_screen)
            return cancel_screen

    donor = FakeDonor()
    service = MaterialTransferService.__new__(MaterialTransferService)

    listing = SimpleNamespace(
        id=1,
        raw_text="В этой категории нет доступных предметов.",
        buttons=[[SimpleNamespace(text="⬅️ Назад к сделке")]],
    )

    asyncio.run(service._cancel_empty_trade("anya", donor, listing))

    assert donor.clicked == ["Назад к сделке", "Отменить"]
