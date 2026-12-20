"""Параллельная передача материалов с доноров на основной аккаунт."""

import asyncio
import json
import os
import re
import time
from pathlib import Path

from config import log

from economy.accounts import PRIMARY_ACCOUNT, trade_username
from telegram.buttons import find_button


STATE_PATH = Path("material_transfer_state.json")
TRADE_TIMEOUT = 90
COMPLETION_TIMEOUT = 75
TRANSFER_INTERVAL = 60 * 60


class MaterialTransferError(RuntimeError):
    """Торговый экран или результат сделки не удалось безопасно подтвердить."""


def _button(msg, label: str) -> bool:
    return find_button(msg, label) is not None


def _is_trade_material_selection(msg) -> bool:
    text = getattr(msg, "raw_text", None) or ""
    return (
        "Сделка #" in text
        and "Выбор предмета" in text
        and "Категория:" in text
        and "Страница:" in text
    )


def _parse_available_quantity(text: str) -> int | None:
    match = re.search(
        r"(?:В наличии|Доступно в инвентаре):\s*(\d+)\s*шт\.?",
        text or "",
        re.IGNORECASE,
    )
    return int(match.group(1)) if match else None


def _is_completed(msg) -> bool:
    text = (getattr(msg, "raw_text", None) or "").casefold()
    return (
        "completed" in text
        or "сделка завершена" in text
        or "передача завершена" in text
        or "обмен завершён" in text
        or "trade завершён" in text
        or "trade завершен" in text
    )


def _read_state() -> dict:
    if not STATE_PATH.exists():
        return {}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MaterialTransferError(
            f"Не удалось прочитать состояние передач {STATE_PATH}: {exc}"
        ) from exc


def _write_state(state: dict) -> None:
    temporary = STATE_PATH.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(STATE_PATH)


class MaterialTransferService:
    """Передаёт материалы от нескольких доноров, принимая сделки одним получателем."""

    def __init__(self, chats: dict[str, object]):
        self.chats = chats
        self.primary = chats[PRIMARY_ACCOUNT]
        self._state_lock = asyncio.Lock()

    @staticmethod
    def _pending_map(state: dict) -> dict:
        pending = state.get("pending")
        if not pending:
            return {}
        # Совместимость с прежним форматом, где хранилась одна сделка.
        if isinstance(pending, dict) and "donor" in pending:
            return {pending["donor"]: pending}
        return pending if isinstance(pending, dict) else {}

    async def accept_incoming_gifts(self) -> None:
        """Единый получатель: принимает входящие предложения от обоих доноров."""
        self.primary.log.info("приём входящих подарков включён")
        while True:
            incoming = await self.primary.wait_trade(
                lambda msg: _button(msg, "Принять подарок"),
                timeout=TRADE_TIMEOUT,
            )
            if incoming is None:
                continue
            if await self.primary.click(incoming, "Принять подарок"):
                self.primary.log.info("принял входящее предложение материалов")

    async def run_once(
        self, *, max_items: int | None = None, donor_names: tuple[str, ...] = ("anya", "lex")
    ) -> None:
        previous = _read_state()
        pending = self._pending_map(previous)
        if pending:
            details = ", ".join(
                f"{item.get('donor')} → {PRIMARY_ACCOUNT}: {item.get('item')}"
                for item in pending.values()
            )
            raise MaterialTransferError(
                "В файле состояния остались незавершённые сделки "
                f"({details}). Автоматически повторять их небезопасно; "
                "сначала проверь сделки в игре и очисти pending вручную."
            )

        donors = [name for name in donor_names if name in self.chats]
        if not donors:
            raise MaterialTransferError("Не подключён ни один аккаунт-донор (anya или lex)")

        results = await asyncio.gather(*(
            self._transfer_all_from(
                donor_name,
                self.chats[donor_name],
                max_items=max_items,
            )
            for donor_name in donors
        ), return_exceptions=True)
        errors = [result for result in results if isinstance(result, BaseException)]
        if errors:
            raise MaterialTransferError(
                "Ошибка параллельной передачи: " + "; ".join(map(str, errors))
            ) from errors[0]

    async def _transfer_all_from(
        self, donor_name: str, donor, *, max_items: int | None = None
    ) -> int:
        transferred = 0
        while max_items is None or transferred < max_items:
            completed = await self._transfer_one(donor_name, donor)
            if not completed:
                donor.log.info("передача материалов: всё свободное уже отправлено")
                return transferred
            transferred += 1
        return transferred

    async def _wait_button(self, chat, label: str, after=None):
        msg = await chat.wait_trade(
            lambda candidate: _button(candidate, label),
            timeout=TRADE_TIMEOUT,
            after_id=after.id if after else None,
            allow_edit_id=after.id if after else None,
            previous_text=(after.raw_text or "") if after else None,
        )
        if msg is None:
            raise MaterialTransferError(
                f"{chat.name}: не дождался экрана с кнопкой «{label}»"
            )
        return msg

    async def _click_next(self, chat, msg, label: str, next_label: str):
        if not await chat.click(msg, label):
            raise MaterialTransferError(f"{chat.name}: не удалось нажать «{label}»")
        return await self._wait_button(chat, next_label, after=msg)

    async def _open_trade_materials(self, donor_name: str, donor):
        await donor.send(f"/trade {trade_username(PRIMARY_ACCOUNT)}")

        screen = await self._wait_button(donor, "Передать бесплатно")
        screen = await self._click_next(
            donor, screen, "Передать бесплатно", "Выбрать предмет"
        )
        screen = await self._click_next(
            donor, screen, "Выбрать предмет", "Мат-лы"
        )
        if not await donor.click(screen, "Мат-лы"):
            raise MaterialTransferError(
                f"{donor_name}: не удалось открыть категорию «Мат-лы»"
            )

        listing = await donor.wait_trade(
            _is_trade_material_selection, timeout=TRADE_TIMEOUT,
            after_id=screen.id, allow_edit_id=screen.id,
            previous_text=screen.raw_text or "",
        )
        if listing is None:
            raise MaterialTransferError(
                f"{donor_name}: не открылся экран выбора материалов в сделке"
            )
        return listing

    async def _cancel_empty_trade(self, donor_name: str, donor, listing) -> None:
        """Закрывает пустую сделку, чтобы она не оставалась активной в игре."""
        back_screen = await self._click_next(
            donor, listing, "Назад к сделке", "Отменить"
        )
        if not await donor.click(back_screen, "Отменить"):
            raise MaterialTransferError(
                f"{donor_name}: пустая сделка открыта, но не удалось нажать «Отменить»"
            )
        donor.log.info(
            "%s: пустая сделка отменена; активный трейд не оставлен",
            donor_name,
        )

    async def _transfer_one(self, donor_name: str, donor) -> bool:
        listing = await self._open_trade_materials(donor_name, donor)

        # Не разбираем список: игра сама сдвигает следующий материал на позицию №1.
        # Если экран явно пустой — завершаем передачу; иначе отсутствие кнопки №1
        # считаем ошибкой, чтобы не объявить материалы закончившимися ошибочно.
        listing_text = listing.raw_text or ""
        if re.search(
            r"(?:нет\s+(?:доступных\s+)?(?:материалов|предметов)|"
            r"(?:материалы|предметы)\s+(?:отсутствуют|закончились))",
            listing_text,
            re.IGNORECASE,
        ):
            donor.log.info("список материалов сделки пуст; закрываю пустую сделку")
            await self._cancel_empty_trade(donor_name, donor, listing)
            return False

        first_item = re.search(
            r"^\s*1\\?\.\s+\*\*(.+?)\*\*",
            listing_text,
            re.MULTILINE,
        )
        item_name = first_item.group(1).strip() if first_item else "материал №1"
        quantity_match = re.search(
            r"В наличии:\s*(\d+)\s*шт\.?",
            listing_text,
            re.IGNORECASE,
        )
        quantity = int(quantity_match.group(1)) if quantity_match else None

        if not await donor.click(listing, "1"):
            raise MaterialTransferError(
                f"{donor_name}: на экране есть список сделки, но не удалось нажать "
                "кнопку предмета №1; передача остановлена для проверки"
            )

        quantity_screen = await donor.wait_trade(
            lambda candidate: (
                _button(candidate, "Всё") or _button(candidate, "1 шт")
            ),
            timeout=TRADE_TIMEOUT,
            after_id=listing.id,
            allow_edit_id=listing.id,
            previous_text=listing.raw_text or "",
        )
        if quantity_screen is None:
            raise MaterialTransferError(
                f"{donor_name}: после выбора предмета №1 не появился экран количества"
            )

        quantity_text = quantity_screen.raw_text or ""
        available_quantity = _parse_available_quantity(
            f"{listing_text}\n{quantity_text}"
        )
        if available_quantity is not None:
            quantity = available_quantity
        if quantity is None or quantity < 1:
            raise MaterialTransferError(
                f"{donor_name}: не удалось определить доступное количество "
                f"предмета «{item_name}»; сделка остановлена"
            )

        if _button(quantity_screen, "Всё"):
            quantity_button = next(
                button.text
                for row in (getattr(quantity_screen, "buttons", None) or [])
                for button in row
                if "всё" in (button.text or "").casefold()
            )
        elif _button(quantity_screen, "1 шт"):
            # Для одиночного предмета игра показывает кнопку «➕1 шт».
            quantity_button = next(
                button.text
                for row in (getattr(quantity_screen, "buttons", None) or [])
                for button in row
                if "1 шт" in (button.text or "").casefold()
            )
        else:
            raise MaterialTransferError(
                f"{donor_name}: нет кнопки выбора количества "
                f"(доступные: {', '.join(button.text for row in (quantity_screen.buttons or []) for button in row)})"
            )
        send_screen = await self._click_next(
            donor, quantity_screen, quantity_button, "Отправить предложение"
        )

        async with self._state_lock:
            state = _read_state()
            pending = self._pending_map(state)
            if donor_name in pending:
                raise MaterialTransferError(
                    f"{donor_name}: уже есть незавершённая сделка в состоянии"
                )
            pending[donor_name] = {
                "donor": donor_name,
                "recipient": PRIMARY_ACCOUNT,
                "item": item_name,
                "quantity": quantity,
                "created_at": int(time.time()),
            }
            state["pending"] = pending
            _write_state(state)

        completion_task = asyncio.create_task(
            donor.wait_trade(_is_completed, timeout=COMPLETION_TIMEOUT)
        )
        try:
            sent = await donor.click(send_screen, "Отправить предложение")
        except Exception:
            completion_task.cancel()
            await asyncio.gather(completion_task, return_exceptions=True)
            raise

        if not sent:
            completion_task.cancel()
            await asyncio.gather(completion_task, return_exceptions=True)
            async with self._state_lock:
                state = _read_state()
                pending = self._pending_map(state)
                pending.pop(donor_name, None)
                state["pending"] = pending
                _write_state(state)
            raise MaterialTransferError(
                f"{donor_name}: не удалось отправить предложение по «{item_name}»"
            )

        completed_message = await completion_task
        completed = completed_message is not None
        if not completed:
            raise MaterialTransferError(
                f"Не получено подтверждение completed для «{item_name}»; "
                "pending сохранён, повторять сделку автоматически нельзя"
            )

        async with self._state_lock:
            state = _read_state()
            pending = self._pending_map(state)
            finished = pending.pop(donor_name, None)
            state["pending"] = pending
            state["last_completed"] = {
                **(finished or {
                    "donor": donor_name,
                    "recipient": PRIMARY_ACCOUNT,
                    "item": item_name,
                    "quantity": quantity,
                }),
                "completed_at": int(time.time()),
            }
            _write_state(state)
        donor.log.info("материал передан и принят: %s x%s", item_name, quantity)
        return True


async def hourly_material_transfer_scheduler(chats: dict[str, object]) -> None:
    """Параллельная передача от всех доноров с единым обработчиком входящих подарков."""
    test_mode = (
        os.getenv("MATERIAL_TRANSFER_TEST_MODE", "").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    donor_names = tuple(name for name in ("anya", "lex") if name in chats)
    if test_mode:
        if PRIMARY_ACCOUNT not in chats or not donor_names:
            log.warning("тестовый перенос отключён: нужны kerdor и хотя бы один донор")
            return
        log.warning(
            "ТЕСТОВЫЙ РЕЖИМ: проверяю параллельную передачу по одному материалу "
            "с каждого подключённого донора"
        )

    if PRIMARY_ACCOUNT not in chats or not donor_names:
        log.warning("перенос материалов отключён: нужны kerdor и хотя бы один донор anya/lex")
        return

    primary = chats[PRIMARY_ACCOUNT]
    service = MaterialTransferService(chats)
    loop = asyncio.get_running_loop()
    next_run = loop.time()

    async def pause_and_lock(chat):
        chat.trade_requested.set()
        chat.trade_finished.clear()
        await chat.activity_lock.acquire()
        chat.trade_active = True
        while not chat.trade_inbox.empty():
            chat.trade_inbox.get_nowait()

    def unlock_and_resume(chat):
        chat.trade_active = False
        chat.trade_requested.clear()
        chat.trade_finished.set()
        chat.activity_lock.release()

    while True:
        if next_run > loop.time():
            await asyncio.sleep(next_run - loop.time())

        locked = []
        accept_task = None
        try:
            # Сначала останавливаем получателя, затем обоих доноров.
            await pause_and_lock(primary)
            locked.append(primary)
            for donor_name in donor_names:
                donor = chats[donor_name]
                await pause_and_lock(donor)
                locked.append(donor)

            accept_task = asyncio.create_task(service.accept_incoming_gifts())
            if test_mode:
                log.warning("ТЕСТОВЫЙ РЕЖИМ: передаю по одному материалу с каждого донора")
                await service.run_once(max_items=1, donor_names=donor_names)
            else:
                log.info(
                    "начинаю параллельную передачу материалов: %s → %s",
                    " и ".join(donor_names), PRIMARY_ACCOUNT,
                )
                await service.run_once(donor_names=donor_names)

        except Exception:
            log.exception("автоматическая передача материалов остановлена")
        finally:
            if accept_task is not None:
                accept_task.cancel()
                await asyncio.gather(accept_task, return_exceptions=True)
            for chat in reversed(locked):
                unlock_and_resume(chat)

        if test_mode:
            log.info(
                "тестовая передача завершена; планировщик остановлен. "
                "Удали MATERIAL_TRANSFER_TEST_MODE и перезапусти бота для обычного режима"
            )
            return

        next_run = loop.time() + TRANSFER_INTERVAL
