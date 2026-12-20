"""Восстановление HP и энергии."""

import asyncio
import random
import re

from config import (COMMAND_DELAY, ENERGY_CHECK_INTERVAL, HP_CHECK_INTERVAL,
                    HP_RESUME_PERCENT, RESPONSE_TIMEOUT)
from parsers.messages import (ENERGY_RESTORED_MARKER, HEAL_EMPTY_MARKER,
                              TOO_MANY_COMMANDS_MARKER)
from parsers.profile import parse_energy, parse_hp
from parsers.text import norm
from telegram.buttons import button_texts, find_button


async def _idle_sleep(chat, seconds: float) -> None:
    """Во время пассивного ожидания освобождает аккаунт для безопасной торговли."""
    lock = getattr(chat, "activity_lock", None)
    if lock is None or not lock.locked():
        await asyncio.sleep(seconds)
        return
    lock.release()
    try:
        await asyncio.sleep(seconds)
    finally:
        # Планировщик торговли мог занять блокировку; дождёмся его завершения.
        await lock.acquire()


async def _command(chat, cmd: str, timeout: float = 20) -> str:
    """Шлёт команду и возвращает нормализованный ответ ('' — ответа нет)."""
    text = ""
    for attempt in range(1, 4):
        await chat.send(cmd)
        msg = await chat.wait(timeout=timeout)
        text = norm(msg.raw_text) if msg else ""
        if TOO_MANY_COMMANDS_MARKER not in text:
            break
        chat.log.warning("игра: слишком много команд — жду %s с", COMMAND_DELAY * attempt)
        await asyncio.sleep(COMMAND_DELAY * attempt)
    chat.log.info("%s → %s", cmd, text[:100])
    return text


def _duration_seconds(text: str):
    """Читает длительность сеанса: «3м 52с», «10 минут», «1 ч 5 мин»."""
    units = re.findall(
        r"([0-9]+)\s*(ч|час(?:а|ов)?|м|мин(?:ут(?:а|ы)?)?|с|сек(?:унд(?:а|ы)?)?)",
        text or "",
        re.IGNORECASE,
    )
    if not units:
        return None

    total = 0
    for value, unit in units:
        unit = unit.lower()
        amount = int(value)
        if unit.startswith(("ч", "час")):
            total += amount * 3600
        elif unit.startswith(("м", "мин")):
            total += amount * 60
        else:
            total += amount
    return total

def _is_recovery_completed(message) -> bool:
    """Распознаёт варианты сообщения об окончании лечения."""
    text = norm(message.raw_text or "")
    return any(marker in text for marker in (
        "восстановление завершено",
        "сеанс завершен",
        "сеанс завершён",
        "лечение завершено",
    ))


async def _recover_in_hot_springs(chat, profile_msg) -> bool:
    """Запускает лечение в источниках, если соответствующая кнопка есть в профиле."""
    # Событийное сообщение иногда приходит без разобранной клавиатуры.
    # Перечитываем его напрямую, прежде чем решать, что кнопки нет.
    profile = profile_msg
    if not button_texts(profile):
        fresh = await chat.client.get_messages(chat.bot, ids=profile_msg.id)
        if fresh:
            profile = fresh
            try:
                await profile.get_buttons()
            except Exception:
                pass

    buttons = button_texts(profile)
    chat.log.info("кнопки профиля #%s: %s", profile.id, buttons or "нет")
    source_button = find_button(profile, "Источники")
    if source_button is None:
        chat.log.info("кнопка «Источники» в профиле не найдена")
        return False

    chat.log.info("в профиле доступна кнопка «Источники» — запускаю восстановление")
    if not await chat.click(profile, source_button.text):
        chat.log.warning("не удалось нажать кнопку «Источники»")
        return False

    screen = await chat.wait(
        lambda m: find_button(m, "Начать восстановление") is not None,
        RESPONSE_TIMEOUT,
    )
    if screen is None:
        chat.log.warning("после входа в источники не появилась кнопка «Начать восстановление»")
        return False
    chat.log.info("экран источников: %s; кнопки: %s",
                  norm(screen.raw_text or "")[:160], button_texts(screen))

    start_button = find_button(screen, "Начать восстановление")
    if not await chat.click(screen, start_button.text):
        chat.log.warning("не удалось нажать «Начать восстановление»")
        return False

    active = await chat.wait(
        lambda m: find_button(m, "Покинуть источники") is not None,
        RESPONSE_TIMEOUT,
    )
    if active is None:
        chat.log.warning("после запуска лечения не появилась кнопка «Покинуть источники»")
        return False
    chat.log.info("сеанс источников активен: %s; кнопки: %s",
                  norm(active.raw_text or "")[:200], button_texts(active))

    remaining = _duration_seconds(active.raw_text)
    if remaining is None:
        chat.log.warning("не смог определить длительность сеанса; текст: %s",
                         norm(active.raw_text or "")[:200])
        return False

    chat.log.info("сеанс горячих источников: ожидаю автоматическое завершение (до %s сек)", remaining)
    completed = await chat.wait(_is_recovery_completed, remaining + 60)
    if completed is None:
        chat.log.warning("за отведённое время не получил сообщение об окончании лечения")
        return False

    chat.log.info("горячие источники завершили лечение автоматически: %s",
                  norm(completed.raw_text)[:160])
    return True

async def read_profile(chat):
    await chat.send("/profile")
    msg = await chat.wait(lambda m: "профиль охотника" in norm(m.raw_text), RESPONSE_TIMEOUT)
    if not msg:
        return None
    if await _recover_in_hot_springs(chat, msg):
        # Источники могли изменить HP и энергию — перечитываем профиль после выхода.
        await chat.send("/profile")
        msg = await chat.wait(lambda m: "профиль охотника" in norm(m.raw_text), RESPONSE_TIMEOUT)
    return msg.raw_text if msg else None


async def recover_hp(chat):
    """Низкое HP: в данж не заходим. Лечим /heal и ждём по профилю, пока HP не поднимется."""
    chat.log.info("низкое HP — в данж не иду")
    no_item = False
    while True:
        if not no_item:
            text = await _command(chat, "/heal")
            no_item = HEAL_EMPTY_MARKER in text
        profile = await read_profile(chat)
        hp = parse_hp(profile) if profile else None
        if hp and hp[0] * 100 >= HP_RESUME_PERCENT * hp[1]:
            chat.log.info("HP в норме: %s/%s", *hp)
            return
        chat.log.info("HP %s, жду", f"{hp[0]}/{hp[1]}" if hp else "не прочитано")
        await _idle_sleep(chat, HP_CHECK_INTERVAL + random.uniform(0, 15))


async def try_restore_energy(chat) -> bool:
    """/energy. True — энергия восстановлена, можно заходить заново."""
    text = await _command(chat, "/energy")
    return ENERGY_RESTORED_MARKER in text


async def wait_for_energy(chat, required):
    """Ждём естественного восстановления энергии (required — стоимость входа, если известна)."""
    chat.log.info("энергии нет, истощение выключено — жду (нужно: %s)", required or "?")
    while True:
        await _idle_sleep(chat, ENERGY_CHECK_INTERVAL + random.uniform(0, 15))
        if not required:
            return
        profile = await read_profile(chat)
        energy = parse_energy(profile) if profile else None
        if energy and energy[0] >= required:
            chat.log.info("энергия %s/%s — хватает", *energy)
            return
        chat.log.info("энергия %s", f"{energy[0]}/{energy[1]}" if energy else "не прочитана")