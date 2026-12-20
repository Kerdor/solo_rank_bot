"""Последовательная передача материалов с доноров на основной аккаунт."""

import asyncio
import json
import os
import re
import time
from pathlib import Path

from config import log

from economy.accounts import PRIMARY_ACCOUNT, trade_username
from inventory.parser import is_inventory_list, parse_inventory_page
from telegram.buttons import find_button


STATE_PATH = Path("material_transfer_state.json")
TRADE_TIMEOUT = 90
COMPLETION_TIMEOUT = 75
TRANSFER_INTERVAL = 60 * 60


class MaterialTransferError(RuntimeError):
    """Торговый экран или результат сделки не удалось безопасно подтвердить."""


def _button(msg, label: str) -> bool:
    return find_button(msg, label) is not None


def _parse_trade_material_page(text: str):
    """Разбирает отдельный экран выбора предмета в окне /trade."""
    page_match = re.search(r"Страница:\s*(\d+)\s*/\s*(\d+)", text, re.IGNORECASE)
    if not page_match:
        return None

    lines = text.splitlines()
    items = []
    for index, line in enumerate(lines):
        match = re.match(r"^\s*(\d+)\\?\.\s+\*\*(.+?)\*\*", line)
        if not match:
            continue
        quantity = None
        for detail in lines[index + 1:index + 3]:
            quantity_match = re.search(
                r"В наличии:\s*(\d+)\s*шт\.?", detail, re.IGNORECASE
            )
            if quantity_match:
                quantity = int(quantity_match.group(1))
                break
        items.append({
            "index": int(match.group(1)),
            "name": match.group(2).strip(),
            "quantity": quantity,
        })

    return {
        "page": int(page_match.group(1)),
        "pages": int(page_match.group(2)),
        "items": items,
    }


def _is_trade_material_selection(msg) -> bool:
    text = getattr(msg, "raw_text", None) or ""
    return (
        "Сделка #" in text
        and "Выбор предмета" in text
        and "Категория:" in text
        and "Страница:" in text
    )


def _is_completed(msg) -> bool:
    text = (getattr(msg, "raw_text", None) or "").casefold()
    return (
        "completed" in text
        or "сделка завершена" in text
        or "передача завершена" in text
        or "обмен завершён" in text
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
    """Передаёт по одному типу материала и принимает каждую сделку на основе."""

    def __init__(self, chats: dict[str, object]):
        self.chats = chats
        self.primary = chats[PRIMARY_ACCOUNT]

    async def run_once(
        self, *, max_items: int | None = None, donor_names: tuple[str, ...] = ("anya", "lex")
    ) -> None:
        previous = _read_state()
        if previous.get("pending"):
            pending = previous["pending"]
            raise MaterialTransferError(
                "В файле состояния осталась незавершённая сделка "
                f"({pending.get('donor')} → {PRIMARY_ACCOUNT}: "
                f"{pending.get('item')}). Автоматически повторять её небезопасно; "
                "сначала проверь сделку в игре и очисти pending вручную."
            )

        donors = [name for name in donor_names if name in self.chats]
        if not donors:
            raise MaterialTransferError("Не подключён ни один аккаунт-донор (anya или lex)")

        transferred = 0
        for donor_name in donors:
            donor = self.chats[donor_name]
            donor.inventory.trade_mode = True
            try:
                transferred += await self._transfer_all_from(
                    donor_name, donor,
                    max_items=None if max_items is None else max_items - transferred,
                )
            finally:
                donor.inventory.trade_mode = False

    async def _materials(self, donor):
        home = await donor.inventory.open()
        listing = await donor.inventory.select_category(home, "materials")
        return await donor.inventory.list_category_all(listing)

    async def _transfer_all_from(
        self, donor_name: str, donor, *, max_items: int | None = None
    ) -> int:
        transferred = 0
        while max_items is None or transferred < max_items:
            entries = await self._materials(donor)
            available = [
                (page, item) for page, item in entries
                if item.quantity is not None and item.quantity > 0
            ]
            unknown = [item.name for _, item in entries if item.quantity is None]
            if unknown:
                raise MaterialTransferError(
                    f"{donor_name}: не удалось разобрать количество у материалов: "
                    + ", ".join(unknown)
                )
            if not available:
                donor.log.info("передача материалов: всё свободное уже отправлено")
                return transferred

            page_number, item = available[0]
            await self._transfer_one(
                donor_name, donor, item.name, item.quantity, page_number, item.index
            )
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

    async def _transfer_one(
        self, donor_name: str, donor, item_name: str, quantity: int,
        target_page: int, target_index: int,
    ) -> None:
        donor.log.info(
            "передача материалов: готовлю %s x%s на %s",
            item_name, quantity, PRIMARY_ACCOUNT,
        )
        await donor.send(f"/trade {trade_username(PRIMARY_ACCOUNT)}")

        screen = await self._wait_button(donor, "Передать бесплатно")
        screen = await self._click_next(
            donor, screen, "Передать бесплатно", "Выбрать предмет"
        )
        screen = await self._click_next(
            donor, screen, "Выбрать предмет", "Мат-лы"
        )
        if not await donor.click(screen, "Мат-лы"):
            raise MaterialTransferError(f"{donor_name}: не удалось открыть категорию «Мат-лы»")

        listing = await donor.wait_trade(
            _is_trade_material_selection, timeout=TRADE_TIMEOUT,
            after_id=screen.id, allow_edit_id=screen.id,
            previous_text=screen.raw_text or "",
        )
        if listing is None:
            raise MaterialTransferError(
                f"{donor_name}: не открылся экран выбора материалов в сделке"
            )

        current = _parse_trade_material_page(listing.raw_text or "")
        if current is None:
            raise MaterialTransferError(
                f"{donor_name}: не распознана пагинация списка материалов сделки"
            )
        while current["page"] < target_page:
            previous_page = current["page"]
            previous_text = listing.raw_text or ""
            if not await donor.click(listing, "➡️"):
                raise MaterialTransferError(
                    f"{donor_name}: нет кнопки следующей страницы материалов сделки"
                )
            listing = await donor.wait_trade(
                lambda msg: (
                    _is_trade_material_selection(msg)
                    and (
                        parsed := _parse_trade_material_page(msg.raw_text or "")
                    ) is not None
                    and parsed["page"] == previous_page + 1
                ),
                timeout=TRADE_TIMEOUT,
                after_id=listing.id,
                allow_edit_id=listing.id,
                previous_text=previous_text,
            )
            if listing is None:
                raise MaterialTransferError(
                    f"{donor_name}: не открылась страница материалов сделки {previous_page + 1}"
                )
            current = _parse_trade_material_page(listing.raw_text or "")

        # Нумерация страниц инвентаря и меню сделки может различаться.
        # Ищем предмет по названию во всех страницах меню сделки.
        selected = None
        while True:
            selected = next(
                (entry for entry in current["items"] if entry["name"] == item_name),
                None,
            )
            if selected is not None:
                break
            if current["page"] >= current["pages"]:
                raise MaterialTransferError(
                    f"{donor_name}: «{item_name}» не найден ни на одной "
                    "странице выбора материалов сделки; передача остановлена"
                )

            previous_page = current["page"]
            previous_text = listing.raw_text or ""
            if not await donor.click(listing, "➡️"):
                raise MaterialTransferError(
                    f"{donor_name}: нет кнопки следующей страницы материалов сделки"
                )
            listing = await donor.wait_trade(
                lambda msg: (
                    _is_trade_material_selection(msg)
                    and (
                        parsed := _parse_trade_material_page(msg.raw_text or "")
                    ) is not None
                    and parsed["page"] == previous_page + 1
                ),
                timeout=TRADE_TIMEOUT,
                after_id=listing.id,
                allow_edit_id=listing.id,
                previous_text=previous_text,
            )
            if listing is None:
                raise MaterialTransferError(
                    f"{donor_name}: не открылась страница материалов сделки "
                    f"{previous_page + 1}"
                )
            current = _parse_trade_material_page(listing.raw_text or "")
        if selected["quantity"] != quantity:
            raise MaterialTransferError(
                f"{donor_name}: количество «{item_name}» в сделке не совпало "
                f"({quantity} → {selected['quantity']}); передача остановлена"
            )

        if not await donor.click(listing, str(selected["index"])):
            raise MaterialTransferError(
                f"{donor_name}: не удалось выбрать «{item_name}»"
            )
        quantity_button = f"Всё ({quantity})"
        quantity_screen = await self._wait_button(donor, quantity_button, after=listing)
        send_screen = await self._click_next(
            donor, quantity_screen, quantity_button, "Отправить предложение"
        )

        state = _read_state()
        state["pending"] = {
            "donor": donor_name,
            "recipient": PRIMARY_ACCOUNT,
            "item": item_name,
            "quantity": quantity,
            "created_at": int(time.time()),
        }
        _write_state(state)

        incoming_task = asyncio.create_task(
            self.primary.wait_trade(
                lambda msg: _button(msg, "Принять подарок"),
                timeout=TRADE_TIMEOUT,
            )
        )
        try:
            sent = await donor.click(send_screen, "Отправить предложение")
        except Exception:
            incoming_task.cancel()
            await asyncio.gather(incoming_task, return_exceptions=True)
            # Результат callback неоднозначен: pending сохраняем для ручной проверки.
            raise

        if not sent:
            incoming_task.cancel()
            await asyncio.gather(incoming_task, return_exceptions=True)
            # click() вернул False: callback не был нажат, предложение не отправлено.
            state = _read_state()
            state.pop("pending", None)
            _write_state(state)
            raise MaterialTransferError(
                f"{donor_name}: не удалось отправить предложение по «{item_name}»"
            )

        incoming = await incoming_task
        if incoming is None:
            raise MaterialTransferError(
                f"{donor_name}: предложение по «{item_name}» отправлено, "
                "но основа не получила кнопку «Принять подарок»; pending сохранён"
            )
        if not await self.primary.click(incoming, "Принять подарок"):
            raise MaterialTransferError(
                f"{PRIMARY_ACCOUNT}: не удалось принять подарок «{item_name}»; pending сохранён"
            )

        completion_tasks = {
            asyncio.create_task(
                donor.wait_trade(_is_completed, timeout=COMPLETION_TIMEOUT)
            ),
            asyncio.create_task(
                self.primary.wait_trade(_is_completed, timeout=COMPLETION_TIMEOUT)
            ),
        }
        done, pending_tasks = await asyncio.wait(
            completion_tasks, return_when=asyncio.FIRST_COMPLETED
        )
        completed = any(task.result() is not None for task in done)
        if not completed and pending_tasks:
            remaining = await asyncio.gather(*pending_tasks)
            completed = any(result is not None for result in remaining)
        else:
            for task in pending_tasks:
                task.cancel()
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)
        if not completed:
            raise MaterialTransferError(
                f"Не получено подтверждение completed для «{item_name}»; "
                "pending сохранён, повторять сделку автоматически нельзя"
            )

        state = _read_state()
        state["last_completed"] = {
            **state.pop("pending"),
            "completed_at": int(time.time()),
        }
        _write_state(state)
        donor.log.info("материал передан и принят: %s x%s", item_name, quantity)


async def hourly_material_transfer_scheduler(chats: dict[str, object]) -> None:
    """Раз в час передаёт материалы между завершёнными циклами аккаунтов.

    Сначала приостанавливает kerdor + anya и выполняет их обмен.
    Затем, не отпуская основной аккаунт, дожидается lex и выполняет второй обмен.
    """
    test_mode = (
        os.getenv("MATERIAL_TRANSFER_TEST_MODE", "").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    if test_mode:
        if PRIMARY_ACCOUNT not in chats or "anya" not in chats:
            log.warning("тестовый перенос отключён: нужны подключённые kerdor и anya")
            return
        donor_names = ("anya",)
        log.warning("ТЕСТОВЫЙ РЕЖИМ: проверяю передачу одного материала anya → kerdor")
    else:
        donor_names = tuple(name for name in ("anya", "lex") if name in chats)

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
        await asyncio.sleep(max(0, next_run - loop.time()))
        locked_donors = []
        primary_locked = False

        try:
            # Основной аккаунт остаётся на паузе между двумя обменами.
            await pause_and_lock(primary)
            primary_locked = True

            for donor_name in donor_names:
                donor = chats[donor_name]
                log.info(
                    "ожидаю завершения текущего цикла %s перед передачей на %s",
                    donor_name, PRIMARY_ACCOUNT,
                )
                await pause_and_lock(donor)
                locked_donors.append(donor)

                try:
                    if test_mode:
                        log.warning("ТЕСТОВЫЙ РЕЖИМ: передаю один материал с anya")
                        await service.run_once(
                            max_items=1, donor_names=(donor_name,)
                        )
                    else:
                        log.info(
                            "начинаю передачу материалов: %s → %s",
                            donor_name, PRIMARY_ACCOUNT,
                        )
                        await service.run_once(donor_names=(donor_name,))
                finally:
                    unlock_and_resume(donor)
                    locked_donors.remove(donor)

                if test_mode:
                    break

        except Exception:
            log.exception("автоматическая передача материалов остановлена")
        finally:
            for donor in reversed(locked_donors):
                unlock_and_resume(donor)
            if primary_locked:
                unlock_and_resume(primary)

        if test_mode:
            log.info(
                "тестовая передача завершена; планировщик остановлен. "
                "Удали MATERIAL_TRANSFER_TEST_MODE и перезапусти бота для обычного режима"
            )
            return

        next_run = loop.time() + TRANSFER_INTERVAL
