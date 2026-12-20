import asyncio
from types import SimpleNamespace

from dungeon.cycle import wait_for_existing_dungeon


class FakeChat:
    def __init__(self, responses):
        self.responses = list(responses)
        self.sent = []
        self.dungeon_until = 123.0
        self.name = "kerdor"
        self.log = SimpleNamespace(
            info=lambda *args, **kwargs: None,
            warning=lambda *args, **kwargs: None,
        )

    async def send(self, command):
        self.sent.append(command)

    async def wait(self, pred=None, timeout=None):
        while self.responses:
            message = self.responses.pop(0)
            if pred is None or pred(message):
                return message
        return None


def test_startup_probe_does_not_start_a_new_dungeon(monkeypatch):
    chat = FakeChat([
        SimpleNamespace(raw_text="Радар врат активирован"),
    ])

    result = asyncio.run(wait_for_existing_dungeon(chat))

    assert result is False
    assert chat.sent == ["/dungeon"]


def test_startup_probe_waits_for_report_if_already_in_dungeon(monkeypatch):
    import dungeon.cycle as cycle

    recorded = []
    monkeypatch.setattr(cycle, "_record_report", lambda _chat, msg: recorded.append(msg))
    report = SimpleNamespace(raw_text="Отчет инстанс-данжа")
    chat = FakeChat([
        SimpleNamespace(raw_text="Вы уже находитесь в данже"),
        report,
    ])

    result = asyncio.run(wait_for_existing_dungeon(chat))

    assert result is True
    assert chat.sent == ["/dungeon"]
    assert recorded == [report]
    assert chat.dungeon_until == 0.0
