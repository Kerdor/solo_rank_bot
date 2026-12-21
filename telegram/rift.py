"""Автоматический скан и перехват нестабильных разломов для основного аккаунта."""

import asyncio
import time
from types import SimpleNamespace

from telethon import events
from telethon.errors import BotResponseTimeoutError

from telegram.buttons import find_button


RIFT_MARKER = "нестабильный разлом"
RIFT_SIGNATURE_PROMPT = "у охотников есть 7 минут, чтобы зафиксировать его сигнатуру"


def _is_rift_message(text: str) -> bool:
    normalized = (text or "").casefold()
    return RIFT_MARKER in normalized and RIFT_SIGNATURE_PROMPT in normalized


def _is_tracked_rift_update(chat_id: int, message_id: int, scanned) -> bool:
    """Проверяет, что редактируется сообщение, в котором бот запускал сканирование."""
    return (int(chat_id), int(message_id)) in scanned


def _find_only_button(message):
    """Возвращает кнопку, только если на сообщении ровно одна inline-кнопка."""
    buttons = [
        button
        for row in (getattr(message, "buttons", None) or [])
        for button in row
    ]
    return buttons[0] if len(buttons) == 1 else None


class RiftInterceptor:
    """Слушает новые сообщения и их правки во всех чатах только аккаунтом kerdor."""

    def __init__(self, chat):
        self.chat = chat
        self._handled: set[tuple[int, int, str]] = set()
        # Сообщения, в которых мы уже нажали «Сканировать ядро».
        # Игра заменяет текст такого сообщения, поэтому для перехвата
        # идентифицируем его по chat_id + message_id, а не по тексту.
        self._scanned: set[tuple[int, int]] = set()
        self._lock = asyncio.Lock()
        chat.client.add_event_handler(
            self._on_new_message, events.NewMessage(incoming=True)
        )
        chat.client.add_event_handler(
            self._on_message_edited, events.MessageEdited(incoming=True)
        )
        chat.log.info("автоперехват разломов включён")
        # Подхватываем сообщение о разломе, которое появилось до перезапуска.
        self._startup_scan_task = asyncio.create_task(self.scan_existing_rifts())

    async def scan_existing_rifts(self, limit: int = 50) -> None:
        """Ищет активные сообщения о разломах в недавней истории чата."""
        try:
            async for message in self.chat.client.iter_messages(self.chat.bot, limit=limit):
                if not _is_rift_message(message.raw_text or ""):
                    continue
                self.chat.log.info(
                    "найден существующий разлом #%s при запуске",
                    message.id,
                )
                event = SimpleNamespace(message=message, chat_id=message.chat_id)
                await self._click_stage(event, "scan", "Сканировать ядро")
        except Exception:
            self.chat.log.exception("ошибка поиска активных разломов при запуске")

    async def _click_stage(
        self, event, stage: str, button_label: str | None,
        received_ns: int | None = None,
    ) -> None:
        received_ns = received_ns or time.perf_counter_ns()
        message = event.message
        message_key = (int(event.chat_id), int(message.id))

        if stage == "scan":
            if not _is_rift_message(message.raw_text or ""):
                return
        elif not _is_tracked_rift_update(*message_key, self._scanned):
            # Отредактированное сообщение уже не содержит исходный текст разлома.
            # Реагируем только на то сообщение, где сами запустили сканирование.
            return

        try:
            await message.get_buttons()
        except Exception:
            pass

        if button_label is None:
            button = _find_only_button(message)
            if button is None:
                self.chat.log.warning(
                    "разлом #%s: ожидалась ровно одна кнопка для стадии %s",
                    message.id, stage,
                )
                return
        else:
            button = find_button(message, button_label)
            if button is None:
                return

        key = (int(event.chat_id), int(message.id), stage)
        async with self._lock:
            if key in self._handled:
                return
            self._handled.add(key)

        if stage == "scan":
            # Ставим метку до callback: игра может отредактировать сообщение
            # раньше, чем button.click() вернёт управление.
            self._scanned.add(message_key)

        try:
            before_click_ns = time.perf_counter_ns()
            self.chat.log.info(
                "разлом #%s [%s]: кнопка найдена за %.1f мс; отправляю нажатие",
                message.id, stage, (before_click_ns - received_ns) / 1_000_000,
            )
            try:
                await self.chat._with_flood(button.click)
            except BotResponseTimeoutError:
                pass  # callback мог сработать, даже если игра не прислала ответ
            finished_ns = time.perf_counter_ns()
            self.chat.log.info(
                "разлом #%s [%s]: callback завершён за %.1f мс (от update до ответа %.1f мс)",
                message.id, stage,
                (finished_ns - before_click_ns) / 1_000_000,
                (finished_ns - received_ns) / 1_000_000,
            )
        except Exception:
            self._handled.discard(key)
            if stage == "scan":
                self._scanned.discard(message_key)
            self.chat.log.exception(
                "не удалось нажать «%s» для разлома #%s",
                button_label, message.id,
            )

    async def _on_new_message(self, event):
        received_ns = time.perf_counter_ns()
        await self._click_stage(event, "scan", "Сканировать ядро", received_ns)

    async def _on_message_edited(self, event):
        received_ns = time.perf_counter_ns()
        # После сканирования игра оставляет на сообщении одну кнопку перехвата.
        # Не привязываемся к её подписи, но не нажимаем при неоднозначности.
        await self._click_stage(event, "intercept", None, received_ns)
