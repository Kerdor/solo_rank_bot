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


def _is_trade_notification(text: str) -> bool:
    """Торговые уведомления нельзя передавать обработчику данжей."""
    normalized = norm(text or "")
    return "trade завершен" in normalized or "trade completed" in normalized


class _TaggedLogger(logging.LoggerAdapter):
    def process(self, msg, kwargs):
        return f"[{self.extra['name']}] {msg}", kwargs


class GameChat:
    def __init__(self, client, bot_username, name, allow_exhausted=False, dungeon_db=None,
                 dungeon_targets=None, action_gap=ACTION_GAP,
                 max_actions_per_minute=MAX_ACTIONS_PER_MINUTE):
        self.client = client
        self.bot = bot_username
        self.name = name
        self.allow_exhausted = allow_exhausted
        self.dungeon_db = dungeon_db
        self.dungeon_targets = dungeon_targets
        # Можно переопределить темп для отдельной утилиты, не меняя основной бот.
        self.action_gap = action_gap
        self.max_actions_per_minute = max_actions_per_minute
        self.capture = MessageCapture(name)
        self.inventory = InventoryManager(self)
        self.log = _TaggedLogger(base_log, {"name": name})
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.trade_inbox: asyncio.Queue = asyncio.Queue()
        self.trade_active = False
        self.trade_requested = asyncio.Event()
        self.trade_finished = asyncio.Event()
        self.trade_finished.set()
        # Один аккаунт не может одновременно проходить данж и выполнять торговые клики.
        self.activity_lock = asyncio.Lock()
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
        client.add_event_handler(
            self._on_dungeons_menu, events.NewMessage(chats="me", pattern=r"(?i)^/dungeons$"))
        client.add_event_handler(
            self._on_dungeon_command, events.NewMessage(chats="me", pattern=r"(?i)^/dungeon(?:\s+.*)?$"))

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
        if self.trade_active:
            self.trade_inbox.put_nowait(msg)
            if classify(event.raw_text or "") == "report":
                self.inbox.put_nowait(msg)
        elif not _is_trade_notification(event.raw_text or ""):
            # Позднее подтверждение сделки не должно ломать следующий цикл данжа.
            self.inbox.put_nowait(msg)

    async def _on_toggle(self, event):
        self.allow_exhausted = event.pattern_match.group(1).lower() == "on"
        state = "вкл" if self.allow_exhausted else "выкл"
        self.log.info("режим истощения: %s", state)
        await event.reply(f"Режим истощения: {state}")

    def _dungeon_catalog(self):
        if self.dungeon_db is None:
            return []
        catalog = []
        for rank, group in self.dungeon_db.data.get("dungeons", {}).items():
            for name, info in group.items():
                catalog.append({
                    "rank": rank,
                    "name": name,
                    "def": info.get("def"),
                })
        return sorted(
            catalog,
            key=lambda item: (
                item["def"] is None,
                item["def"] if item["def"] is not None else float("inf"),
                item["rank"],
                item["name"].casefold(),
            ),
        )

    def _render_dungeons_menu(self):
        if self.dungeon_targets is None:
            return "Управление маршрутами данжей не подключено."
        config = self.dungeon_targets.get(self.name)
        mode = "строгий" if config["mode"] == "strict" else "гибкий"
        lines = [
            f"Маршрут данжей аккаунта «{self.name}»",
            f"Режим: {mode}",
            "",
            "Цели по приоритету:",
        ]
        if config["targets"]:
            for index, target in enumerate(config["targets"], 1):
                lines.append(f'{index}. [{target["rank"]}] {target["name"]}')
        else:
            lines.append("Список пуст — используется обычный выбор данжей.")
        lines.extend([
            "",
            "Команды:",
            "/dungeon add 1 — добавить данж №1 из каталога",
            "/dungeon add E|Название — добавить по рангу и названию",
            "/dungeon remove 1 — удалить цель №1 из маршрута",
            "/dungeon mode strict — только цели из списка",
            "/dungeon mode flex — цели в приоритете, затем обычный выбор",
            "/dungeon clear — очистить маршрут",
            "",
            "Уже обнаруженные данжи:",
        ])
        catalog = self._dungeon_catalog()
        if catalog:
            for index, item in enumerate(catalog[:30], 1):
                defense = item["def"] if item["def"] is not None else "?"
                lines.append(f'{index}. [{item["rank"]}] {item["name"]} — DEF {defense}')
            if len(catalog) > 30:
                lines.append(f"... и ещё {len(catalog) - 30}")
        else:
            lines.append("Каталог пока пуст. Он заполнится после получения радара.")
        return "\n".join(lines)

    async def _on_dungeons_menu(self, event):
        await event.reply(self._render_dungeons_menu())

    async def _on_dungeon_command(self, event):
        if self.dungeon_targets is None:
            await event.reply("Хранилище маршрутов не подключено.")
            return
        parts = (event.raw_text or "").strip().split(maxsplit=2)
        if len(parts) < 2:
            await event.reply(self._render_dungeons_menu())
            return

        action = parts[1].lower()
        argument = parts[2].strip() if len(parts) > 2 else ""

        if action == "add":
            if not argument:
                await event.reply("Укажи номер из каталога или ранг|название. Пример: /dungeon add 1")
                return
            if argument.isdigit():
                catalog = self._dungeon_catalog()
                index = int(argument)
                if not 1 <= index <= len(catalog):
                    await event.reply(f"В каталоге нет данжа с номером {index}. Открой /dungeons.")
                    return
                target = catalog[index - 1]
                rank, name = target["rank"], target["name"]
            elif "|" in argument:
                rank, name = (part.strip() for part in argument.split("|", 1))
            else:
                await event.reply("Формат: /dungeon add 1 или /dungeon add E|Название")
                return
            try:
                added = self.dungeon_targets.add(self.name, rank, name)
            except ValueError as exc:
                await event.reply(str(exc))
                return
            result = "Добавил" if added else "Этот данж уже есть в маршруте"
            await event.reply(f"{result}: [{rank}] {name}\n\n{self._render_dungeons_menu()}")
            return

        if action == "remove":
            if not argument.isdigit():
                await event.reply("Укажи номер цели из маршрута. Открой /dungeons.")
                return
            removed = self.dungeon_targets.remove(self.name, int(argument))
            if removed is None:
                await event.reply("Цель с таким номером не найдена.")
            else:
                await event.reply(
                    f'Удалил: [{removed["rank"]}] {removed["name"]}\n\n{self._render_dungeons_menu()}'
                )
            return

        if action == "clear":
            count = self.dungeon_targets.clear(self.name)
            await event.reply(f"Маршрут очищен. Удалено целей: {count}.")
            return

        if action == "mode":
            try:
                self.dungeon_targets.set_mode(self.name, argument.lower())
            except ValueError as exc:
                await event.reply(f"{exc}\nИспользование: /dungeon mode strict|flex")
                return
            await event.reply(self._render_dungeons_menu())
            return

        await event.reply(self._render_dungeons_menu())

    # ---- примитивы ----
    def drain(self):
        # Во время торговли обычная очередь принадлежит ожиданию отчёта данжа.
        if self.trade_active:
            return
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

    async def wait_trade(self, pred=None, timeout=RESPONSE_TIMEOUT, after_id=None,
                         allow_edit_id=None, previous_text=None):
        """Ожидает сообщения торгового сценария отдельно от очереди данжей."""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            left = end - loop.time()
            if left <= 0:
                return None
            try:
                msg = await asyncio.wait_for(self.trade_inbox.get(), left)
            except asyncio.TimeoutError:
                return None
            if after_id is not None and msg.id <= after_id:
                is_expected_edit = (
                    allow_edit_id is not None
                    and msg.id == allow_edit_id
                )
                if not is_expected_edit:
                    continue
            if pred is None or pred(msg):
                return msg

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
