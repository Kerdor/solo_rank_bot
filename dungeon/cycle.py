"""Один заход в данж: /dungeon → врата → сложность → вход → отчёт."""

import asyncio
import time

from config import (DEFAULT_DUNGEON_ETA_MINUTES, ENERGY_CHECK_INTERVAL, ENTER_WEAKEST_IF_NONE_SAFE,
                    NO_GATES_WAIT, REPORT_EXTRA_WAIT, RESPONSE_TIMEOUT, RETRY_DELAY,
                    STALE_DUNGEON_WAIT)
from dungeon.recovery import read_profile, recover_hp, try_restore_energy, wait_for_energy
from dungeon.selector import choose_difficulty, choose_dungeon, choose_weakest
from parsers.dungeon import (parse_difficulties, parse_dungeons, parse_effective_power,
                             parse_eta_minutes)
from parsers.messages import EXHAUSTION_BUTTON, RISK_ENTRY_BUTTON, classify
from parsers.profile import parse_power
from parsers.report import parse_report


def _record_report(chat, msg):
    """Разбирает и сохраняет отчёт, если он ещё не обрабатывался."""
    info = parse_report(msg.raw_text)
    database = getattr(chat, "dungeon_db", None)
    if database is not None:
        if database.record_report(info, chat.name, msg.id):
            chat.log.info("добыча сохранена в общей базе: %s [%s]",
                          info["dungeon_name"], info["rank"])
    hp = f"{info['hp'][0]}/{info['hp'][1]}" if info["hp"] else "?"
    chat.log.info("отчёт: %s, HP %s", info["result"], hp)
    return info


async def wait_report(chat, timeout: float) -> bool:
    msg = await chat.wait(lambda m: classify(m.raw_text or "") == "report", timeout)
    if msg is None:
        chat.log.warning("отчёт не пришёл за %s с", int(timeout))
        return False
    chat.dungeon_until = 0.0
    _record_report(chat, msg)
    return True


def _busy_left(chat) -> float:
    """Сколько секунд, по нашим расчётам, данж ещё идёт (≤0 — не идёт)."""
    return getattr(chat, "dungeon_until", 0.0) - time.monotonic()


async def _await_dungeon(chat, seconds: float) -> bool:
    """Помечаем, что данж идёт, и ждём отчёт, ничего не отправляя."""
    chat.dungeon_until = time.monotonic() + seconds
    return await wait_report(chat, seconds)


async def wait_running_dungeon(chat) -> bool:
    """Если данж ещё идёт — ждём отчёт и команды не шлём. True — ждали."""
    left = _busy_left(chat)
    if left <= 0:
        return False
    chat.log.info("данж ещё идёт — жду отчёт (до %s с), команды не шлю", int(left))
    await wait_report(chat, left)
    chat.dungeon_until = 0.0
    return True


async def find_open_radar(chat):
    """Игра сказала «радар уже открыт» — ищем его карточку среди последних сообщений."""
    for m in await chat.client.get_messages(chat.bot, limit=20):
        if classify(m.raw_text or "") == "radar":
            return m
    return None


async def wait_for_existing_dungeon(chat) -> bool:
    """На старте проверяет текущий данж, не начиная новый."""
    while True:
        await chat.send("/dungeon")
        msg = await chat.wait(timeout=RESPONSE_TIMEOUT)
        if msg is None:
            chat.log.warning("стартовая проверка: /dungeon не ответил; повторяю")
            await asyncio.sleep(RETRY_DELAY)
            continue

        kind = classify(msg.raw_text or "")
        if kind in {"radar", "radar_open", "low_hp", "low_energy"}:
            chat.log.info("стартовая проверка: активного данжа нет, новый не запускаю")
            return False

        if kind == "report":
            chat.dungeon_until = 0.0
            _record_report(chat, msg)
            return True

        if kind in {"already_in_dungeon", "started"}:
            if kind == "started":
                eta = parse_eta_minutes(msg.raw_text or "") or DEFAULT_DUNGEON_ETA_MINUTES
                timeout = eta * 60 + REPORT_EXTRA_WAIT
            else:
                timeout = STALE_DUNGEON_WAIT + REPORT_EXTRA_WAIT
            chat.log.info("на старте аккаунт уже в данже — жду отчёт")
            if await wait_report(chat, timeout):
                return True
            chat.log.warning("отчёт пока не пришёл; повторно проверяю состояние данжа")
            continue

        chat.log.warning(
            "стартовая проверка: не удалось определить состояние (%s); "
            "торговлю пока не начинаю",
            (msg.raw_text or "").replace("\n", " ")[:180],
        )
        await asyncio.sleep(RETRY_DELAY)


async def run_cycle(chat) -> bool:
    """True — заход обработан штатно (можно идти дальше), False — что-то пошло не так (пауза)."""
    if await wait_running_dungeon(chat):
        return True
    await chat.send("/dungeon")
    msg = await chat.wait(timeout=RESPONSE_TIMEOUT)
    power = None
    required_energy = None
    entered = False          # вход в данж уже подтверждён — он мог начаться, даже если ответа нет

    for _ in range(12):
        if msg is None:
            if entered:
                chat.log.info("после входа нет сообщения — данж, похоже, идёт, жду отчёт")
                return await _await_dungeon(
                    chat, DEFAULT_DUNGEON_ETA_MINUTES * 60 + REPORT_EXTRA_WAIT)
            chat.log.warning("данж: нет ответа от бота")
            return False
        text = msg.raw_text or ""
        kind = classify(text)
        chat.log.info("данж: %s", kind)

        # ---- предупреждения: кнопку «Отмена» не трогаем ----
        if kind == "low_hp":
            await recover_hp(chat)
            return True

        if kind == "low_energy":
            if await try_restore_energy(chat):
                return True                      # энергия есть → /dungeon заново
            if chat.allow_exhausted:
                if await chat.click(msg, EXHAUSTION_BUTTON):
                    entered = True
                    msg = await chat.wait(timeout=RESPONSE_TIMEOUT, after_id=msg.id)
                    continue
                chat.log.warning("истощение включено, но кнопки «%s» нет", EXHAUSTION_BUTTON)
                await asyncio.sleep(ENERGY_CHECK_INTERVAL)
                return True
            await wait_for_energy(chat, required_energy)
            return True

        # ---- служебные ----
        if kind == "radar_open":
            msg = await find_open_radar(chat)
            if msg is None:
                chat.log.warning("радар уже открыт, но карточка не найдена")
                await asyncio.sleep(RETRY_DELAY)
                return False
            continue

        if kind == "already_in_dungeon":
            left = _busy_left(chat)
            chat.log.info("уже в данже — жду отчёт, команды не шлю")
            await _await_dungeon(chat, left if left > 60 else STALE_DUNGEON_WAIT + REPORT_EXTRA_WAIT)
            return True

        # ---- основной путь ----
        if kind == "radar":
            try:
                entries = parse_dungeons(text)
            except ValueError as e:
                chat.log.error("%s", e)
                return False
            database = getattr(chat, "dungeon_db", None)
            if database is not None:
                database.discover(entries)
            power = parse_effective_power(text)
            if power is None:
                profile = await read_profile(chat)
                power = parse_power(profile) if profile else None
            if power is None:
                chat.log.error("не смог определить мощь")
                return False

            targets = getattr(chat, "dungeon_targets", None)
            route = targets.get(chat.name) if targets is not None else {"mode": "strict", "targets": []}
            route_targets = route["targets"]
            gate = targets.choose(chat.name, entries, power) if route_targets else None
            if gate is not None:
                chat.log.info("маршрут: выбрана цель [%s] «%s»", gate["rank"], gate["name"])
            elif route_targets and route["mode"] == "strict":
                names = ", ".join(f'[{item["rank"]}] {item["name"]}' for item in route_targets)
                chat.log.warning(
                    "строгий маршрут: среди безопасных врат нет доступной цели (%s); жду %s с",
                    names, NO_GATES_WAIT,
                )
                await asyncio.sleep(NO_GATES_WAIT)
                return True
            else:
                gate = choose_dungeon(entries, power, await chat.favorite_defs())

            if gate is None and (not route_targets or route["mode"] != "strict") and ENTER_WEAKEST_IF_NONE_SAFE:
                gate = choose_weakest(entries)
                chat.log.warning("безопасных врат нет (мощь %s) — иду в самые слабые: #%s DEF %s",
                                 power, gate["idx"], gate["def"])
            if gate is None:
                chat.log.warning("нет подходящих врат (мощь %s) — жду %s с", power, NO_GATES_WAIT)
                await asyncio.sleep(NO_GATES_WAIT)
                return True
            required_energy = gate["energy"]
            chat.log.info("врата #%s «%s» (DEF %s, вход %s EN), мощь %s",
                          gate["idx"], gate["name"], gate["def"], gate["energy"], power)
            previous_text = msg.raw_text or ""
            if not await chat.click(msg, f"Войти #{gate['idx']}"):
                return False
            msg = await chat.wait(timeout=RESPONSE_TIMEOUT, after_id=msg.id,
                                  allow_edit_id=msg.id, previous_text=previous_text)
            continue

        if kind == "difficulty":
            levels = parse_difficulties(text)
            if not levels:
                chat.log.error("не разобрал сложности:\n%s", text)
                return False
            name = choose_difficulty(levels, power)
            if name is None:
                name = min(levels, key=levels.get)
                chat.log.warning("безопасной сложности нет — беру самую лёгкую: %s", name)
            chat.log.info("сложность: %s", name)
            if not await chat.click(msg, name):
                return False
            entered = True
            msg = await chat.wait(timeout=RESPONSE_TIMEOUT, after_id=msg.id)
            continue

        if kind == "risk_confirmation":
            chat.log.warning("игра требует подтверждения опасного входа — нажимаю «%s»",
                             RISK_ENTRY_BUTTON)
            if not await chat.click(msg, RISK_ENTRY_BUTTON):
                chat.log.warning("подтверждение риска найдено, но кнопка «%s» отсутствует",
                                 RISK_ENTRY_BUTTON)
                return False
            entered = True
            msg = await chat.wait(timeout=RESPONSE_TIMEOUT, after_id=msg.id)
            continue

        if kind == "started":
            eta = parse_eta_minutes(text) or DEFAULT_DUNGEON_ETA_MINUTES
            return await _await_dungeon(chat, eta * 60 + REPORT_EXTRA_WAIT)

        if kind == "report":
            chat.dungeon_until = 0.0
            _record_report(chat, msg)
            return True

        if entered or _busy_left(chat) > 0:
            chat.log.info("данж: непонятное сообщение, но данж, похоже, идёт — жду отчёт:\n%s", text)
            return await _await_dungeon(
                chat, max(_busy_left(chat), DEFAULT_DUNGEON_ETA_MINUTES * 60 + REPORT_EXTRA_WAIT))

        chat.log.warning("данж: неизвестное сообщение:\n%s", text)
        return False

    return False
