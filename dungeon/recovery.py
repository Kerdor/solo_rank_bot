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
from telegram.buttons import find_button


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
    """Читает длительность вида «3м 52с»."""
    match = re.search(r"(?:(\d+)\s*м)?\s*(\d+)\s*с", text or "")
    if not match or not any(match.groups()):
        return None
    return int(match[1] or 0) * 60 + int(match[2] or 0)


async def _recover_in_hot_springs(chat, profile_msg) -> bool:
    """Если в профиле появилась кнопка «Источники», запускает лечение и выходит после сеанса."""
    if not find_button(profile_msg, "Источники"):
        return False

    chat.log.info("в профиле доступны горячие источники — запускаю восстановление")
    if not await chat.click(profile_msg, "Источники"):
        return False

    screen = await chat.wait(
        lambda m: "горячие источники" in norm(m.raw_text or "")
        and find_button(m, "Начать восстановление"),
        RESPONSE_TIMEOUT,
    )
    if screen is None:
        chat.log.warning("не получил экран горячих источников")
        return False

    if not await chat.click(screen, "Начать восстановление"):
        return False

    active = await chat.wait(
        lambda m: "активный сеанс" in norm(m.raw_text or "")
        and find_button(m, "Покинуть источники"),
        RESPONSE_TIMEOUT,
    )
    if active is None:
        chat.log.warning("не получил подтверждение начала лечения в источниках")
        return False

    remaining = _duration_seconds(active.raw_text)
    if remaining is None:
        chat.log.warning("не смог определить длительность сеанса горячих источников")
        return False

    chat.log.info("сеанс горячих источников: ожидаю автоматическое завершение (до %s сек)", remaining)
    completed = await chat.wait(
        lambda m: "восстановление завершено" in norm(m.raw_text or ""),
        remaining + 60,
    )
    if completed is None:
        chat.log.warning("не получил сообщение об автоматическом завершении лечения")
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