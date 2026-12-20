"""Запуск: заполни .env (см. .env.example) и выполни  python main.py"""

import asyncio
import os
import random

from telethon import TelegramClient

from config import (ACCOUNTS, API_HASH, API_ID, BOT_USERNAME, RETRY_DELAY,
                    RUN_DAILY_ON_START, START_STAGGER, log)
from daily.runner import run_daily
from daily.state import is_completed_today, mark_completed, utc_today
from dungeon.cycle import run_cycle, wait_for_existing_dungeon
from dungeon.database import DungeonDatabase
from dungeon.targets import DungeonTargets
from economy.material_transfer import hourly_material_transfer_scheduler
from telegram.chat import GameChat
from telegram.rift import RiftInterceptor


def check_config():
    if not API_ID or not API_HASH:
        raise SystemExit("Заполни API_ID и API_HASH в .env")
    if not BOT_USERNAME or not ACCOUNTS:
        raise SystemExit("В .env нужны BOT_USERNAME и хотя бы один аккаунт (SESSION_NAME_1)")


async def account_loop(chat: GameChat, delay: float):
    await asyncio.sleep(delay)
    if RUN_DAILY_ON_START:
        chat.daily_requested.set()
    chat.log.info("работаю; режим истощения: %s", "вкл" if chat.allow_exhausted else "выкл")
    while True:
        if chat.trade_requested.is_set():
            await chat.trade_finished.wait()
            continue
        async with chat.activity_lock:
            # Повторная проверка закрывает гонку между проверкой события и захватом блокировки.
            if chat.trade_requested.is_set():
                continue
            if chat.daily_requested.is_set():
                chat.daily_requested.clear()
                if is_completed_today(chat.name):
                    chat.log.info("daily: сегодня уже выполнены (UTC) — пропускаю")
                else:
                    try:
                        if await run_daily(chat):
                            mark_completed(chat.name)
                            chat.log.info("daily: дата выполнения сохранена (UTC %s)",
                                          utc_today())
                    except Exception:
                        chat.log.exception("daily: ошибка")
            try:
                ok = await run_cycle(chat)
            except Exception:
                chat.log.exception("данж: ошибка")
                ok = False
        await asyncio.sleep(random.uniform(3, 6) if ok else RETRY_DELAY)


async def main():
    check_config()
    os.makedirs("auth", exist_ok=True)
    dungeon_db = DungeonDatabase()  # единое хранилище для всех аккаунтов
    dungeon_targets = DungeonTargets()  # маршруты отдельно для каждого аккаунта
    chats = []
    for acc in ACCOUNTS:
        client = TelegramClient(acc["session"], API_ID, API_HASH)
        await client.start(phone=acc["phone"]) if acc.get("phone") else await client.start()
        chats.append(GameChat(
            client, BOT_USERNAME, acc["name"], acc.get("allow_exhausted", False),
            dungeon_db, dungeon_targets,
        ))
        log.info("[%s] вошёл", acc["name"])

    chat_map = {chat.name: chat for chat in chats}
    if "kerdor" in chat_map:
        RiftInterceptor(chat_map["kerdor"])
    transfer_enabled = "kerdor" in chat_map and any(
        name in chat_map for name in ("anya", "lex")
    )

    if transfer_enabled:
        test_mode = os.getenv("MATERIAL_TRANSFER_TEST_MODE", "").strip().lower() in {
            "1", "true", "yes", "on"
        }
        donor_names = ("anya",) if test_mode else ("anya", "lex")
        startup_accounts = ("kerdor",) + tuple(
            name for name in donor_names if name in chat_map
        )
        log.info("проверяю активные данжи перед стартовой передачей")
        for name in startup_accounts:
            await wait_for_existing_dungeon(chat_map[name])

    # Планировщик запускается первым и блокирует аккаунты до старта их обычных циклов.
    tasks = []
    if transfer_enabled:
        tasks.append(hourly_material_transfer_scheduler(chat_map))
    tasks.extend(
        account_loop(chat, i * random.uniform(*START_STAGGER))
        for i, chat in enumerate(chats)
    )
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
