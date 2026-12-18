"""Фейковый чат для проверки логики без Telegram."""

import logging
from itertools import count
from collections import deque

from telegram.buttons import find_button


class Btn:
    def __init__(self, text):
        self.text = text


_message_ids = count(1)


class Msg:
    def __init__(self, text, buttons=(), message_id=None):
        self.id = next(_message_ids) if message_id is None else message_id
        self.raw_text = text
        self.buttons = [[Btn(t)] for t in buttons] or None


def _as_list(x):
    return x if isinstance(x, list) else [x]


class FakeChat:
    """on_send: {команда: [ответ, ...]}, on_click: {кнопка: [ответ, ...]} — ответы выдаются по очереди."""

    def __init__(self, on_send=None, on_click=None, allow_exhausted=False):
        self.queue = deque()
        self.sent, self.clicked = [], []
        self.on_send = {k: deque(v) for k, v in (on_send or {}).items()}
        self.on_click = {k: deque(v) for k, v in (on_click or {}).items()}
        self.allow_exhausted = allow_exhausted
        self.log = logging.getLogger("fake")
        self.bot = "solo_rank_bot"

    async def send(self, text):
        self.sent.append(text)
        q = self.on_send.get(text)
        if q:
            self.queue.extend(_as_list(q.popleft()))

    async def wait(self, pred=None, timeout=0, after_id=None,
                   allow_edit_id=None, previous_text=None):
        while self.queue:
            msg = self.queue.popleft()
            if after_id is not None and msg.id <= after_id:
                is_expected_edit = (
                    allow_edit_id is not None
                    and msg.id == allow_edit_id
                    and (msg.raw_text or "") != (previous_text or "")
                )
                if not is_expected_edit:
                    continue
            if pred is None or pred(msg):
                return msg
        return None

    async def click(self, msg, text):
        if find_button(msg, text) is None:
            return False
        self.clicked.append(text)
        q = self.on_click.get(text)
        if q:
            self.queue.extend(_as_list(q.popleft()))
        return True

    async def favorite_defs(self):
        return []
