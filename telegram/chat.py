"""Обёртка над одним аккаунтом: очередь сообщений игры (новые + правки), отправка, клики."""

import asyncio
import logging
import random
import time
from collections import deque

from telethon import events
from telethon.errors import BotResponseTimeoutError, FloodWaitError

from config import ACTION_GAP, FLOOD_SLOW_MINUTES, MAX_ACTIONS_PER_MINUTE, RESPONSE_TIMEOUT
from config import log as base_log
from parsers.messages import DAILY_NOTICE_MARKER, classify
from parsers.text import norm
from telegram.buttons import button_texts, find_button
from telegram.capture import MessageCapture
from inventory.manager import InventoryManager


class _TaggedLogger(logging.LoggerAdapter):
    def process(self, msg, kwargs):
        return f"[{self.extra['name']}] {msg}", kwargs


class GameChat:
    def __init__(self, client, bot_username, name, allow_exhausted=False, dungeon_db=None,
                 action_gap=ACTION_GAP, max_actions_per_minute=MAX_ACTIONS_PER_MINUTE):
        self.client = client
        self.bot = bot_username
        self.name = name
        self.allow_exhausted = allow_exhausted
        self.dungeon_db = dungeon_db
        # Можно переопределить темп для отдельной утилиты, не меняя основной бот.
        self.action_gap = action_gap
        self.max_actions_per_minute = max_actions_per_minute
        self.capture = MessageCapture(name)
        self.inventory = InventoryManager(self)
        self.log = _TaggedLogger(base_log, {"name": name})
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.daily_requested = asyncio.Event()
        self._action_times = deque()     # когда были последние действия (для потолка в минуту)
        self._last_action = 0.0
        self._slow_until = 0.0           # до этого момента работаем медленнее (после FloodWait)
        self.dungeon_until = 0.0         # до этого момента (monotonic) данж ещё идёт — команды не шлём

        client.add_event_handler(
            self._on_game_message, events.NewMessage(chats=bot_username, incoming=True))
        client.add_event_handler(
            self._on_game_message, events.MessageEdited(chats=bot_username, incoming=True))
        client.add_event_handler(
            self._on_toggle, events.NewMessage(chats="me", pattern=r"(?i)^/exhaust (on|off)$"))

    # ---- события ----
    async def _on_game_message(self, event):
        if DAILY_NOTICE_MARKER in norm(event.raw_text):
            self.daily_requested.set()
        if classify(event.raw_text or "") == "report":
            self.dungeon_until = 0.0
        msg = event.message
        try:
            await msg.get_buttons()   # без этого msg.buttons у события часто пустые
        except Exception:
            pass
        self.capture.record(msg, "edited" if getattr(event, "edit_date", None) else "new")
        self.inbox.put_nowait(msg)

    async def _on_toggle(self, event):
        self.allow_exhausted = event.pattern_match.group(1).lower() == "on"
        state = "вкл" if self.allow_exhausted else "выкл"
        self.log.info("режим истощения: %s", state)
        await event.reply(f"Режим истощения: {state}")

    # ---- примитивы ----
    def drain(self):
        while not self.inbox.empty():
            self.inbox.get_nowait()

    async def _throttle(self):
        """Пауза перед отправкой/нажатием: не чаще ACTION_GAP и не больше MAX_ACTIONS_PER_MINUTE в минуту."""
        slow = 2 if time.monotonic() < self._slow_until else 1
        gap = random.uniform(*self.action_gap) * slow
        cap = max(1, self.max_actions_per_minute // slow)
        now = time.monotonic()
        while self._action_times and now - self._action_times[0] >= 60:
            self._action_times.popleft()
        wait = self._last_action + gap - now
        if len(self._action_times) >= cap:
            wait = max(wait, self._action_times[0] + 60 - now + random.uniform(0.5, 2))
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_action = time.monotonic()
        self._action_times.append(self._last_action)

    async def _with_flood(self, fn):
        while True:
            try:
                return await fn()
            except FloodWaitError as e:
                self._slow_until = time.monotonic() + FLOOD_SLOW_MINUTES * 60
                self.log.warning("FloodWait %s c — жду и замедляюсь на %s мин",
                                 e.seconds, FLOOD_SLOW_MINUTES)
                await asyncio.sleep(e.seconds + random.uniform(3, 10))

    async def send(self, text: str):
        self.drain()
        await self._throttle()
        await self._with_flood(lambda: self.client.send_message(self.bot, text))

    async def wait(self, pred=None, timeout=RESPONSE_TIMEOUT, after_id=None,
                   allow_edit_id=None, previous_text=None):
        """Ждёт новое сообщение; при allow_edit_id принимает изменение именно указанного сообщения."""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            left = end - loop.time()
            if left <= 0:
                return None
            try:
                msg = await asyncio.wait_for(self.inbox.get(), left)
            except asyncio.TimeoutError:
                return None

            if after_id is not None and msg.id <= after_id:
                is_expected_edit = (
                    allow_edit_id is not None
                    and msg.id == allow_edit_id
                    and (msg.raw_text or "") != (previous_text or "")
                )
                if not is_expected_edit:
                    self.log.debug("игнорирую старое сообщение #%s (ожидаю ID > %s)",
                                   msg.id, after_id)
                    continue
                self.log.info("получено обновление прежнего сообщения #%s", msg.id)

            if pred is None or pred(msg):
                return msg
            self.log.debug("пропускаю сообщение #%s, тип=%s: %s",
                           msg.id, classify(msg.raw_text or ""),
                           (msg.raw_text or "").replace("\n", " ")[:180])

    async def click(self, msg, text: str) -> bool:
        btn = find_button(msg, text)
        for _ in range(4):                    # кнопки могут добавиться правкой чуть позже
            if btn is not None:
                break
            await asyncio.sleep(1.5)
            fresh = await self.client.get_messages(self.bot, ids=msg.id)   # свежая копия с кнопками
            if fresh:
                msg = fresh
                btn = find_button(msg, text)
        if btn is None:
            self.log.warning("нет кнопки %r (есть: %s; reply_markup: %s)", text,
                             button_texts(msg), type(getattr(msg, "reply_markup", None)).__name__)
            return False
        self.drain()
        await self._throttle()
        try:
            await self._with_flood(btn.click)
        except BotResponseTimeoutError:
            pass  # игра не ответила на callback, но нажатие дошло
        self.log.info("нажал: %s", btn.text)
        return True

    async def favorite_defs(self) -> list:
        """Приоритетные данжи: последнее сообщение из цифр (DEF через пробел) в «Избранном»."""
        async for m in self.client.iter_messages("me", limit=20):
            parts = (m.raw_text or "").split()
            if parts and all(p.isdigit() for p in parts):
                return [int(p) for p in parts]
        return []
