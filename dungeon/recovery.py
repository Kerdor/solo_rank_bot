"""Восстановление HP и энергии."""

import asyncio
import random

from config import (COMMAND_DELAY, ENERGY_CHECK_INTERVAL, HP_CHECK_INTERVAL,
                    HP_RESUME_PERCENT, RESPONSE_TIMEOUT)
from parsers.messages import (ENERGY_RESTORED_MARKER, HEAL_EMPTY_MARKER,
                              TOO_MANY_COMMANDS_MARKER)
from parsers.profile import parse_energy, parse_hp
from parsers.text import norm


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


async def read_profile(chat):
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
        await asyncio.sleep(HP_CHECK_INTERVAL + random.uniform(0, 15))


async def try_restore_energy(chat) -> bool:
    """/energy. True — энергия восстановлена, можно заходить заново."""
    text = await _command(chat, "/energy")
    return ENERGY_RESTORED_MARKER in text


async def wait_for_energy(chat, required):
    """Ждём естественного восстановления энергии (required — стоимость входа, если известна)."""
    chat.log.info("энергии нет, истощение выключено — жду (нужно: %s)", required or "?")
    while True:
        await asyncio.sleep(ENERGY_CHECK_INTERVAL + random.uniform(0, 15))
        if not required:
            return
        profile = await read_profile(chat)
        energy = parse_energy(profile) if profile else None
        if energy and energy[0] >= required:
            chat.log.info("энергия %s/%s — хватает", *energy)
            return
        chat.log.info("энергия %s", f"{energy[0]}/{energy[1]}" if energy else "не прочитана")