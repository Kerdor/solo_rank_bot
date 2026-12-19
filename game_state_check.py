"""Безопасная проверка чтения профиля и построения GameState.

Запускать отдельно от main.py. Скрипт отправляет только /profile:
он не запускает лечение, данжи, ежедневки и не меняет персонажа.
"""

import asyncio

from telethon import TelegramClient

from config import ACCOUNTS, API_HASH, API_ID, BOT_USERNAME
from game_state import build_game_state
from parsers.text import norm
from telegram.chat import GameChat


async def ask(prompt: str) -> str:
    return (await asyncio.to_thread(input, prompt)).strip()


def print_state(state):
    print("\n=== GAME STATE ===")
    print(f"Аккаунт: {state.account}")
    print(f"Снимок: {state.observed_at.isoformat()}")
    print(f"ID сообщения: {state.source_message_id}")
    print(f"Мощь: {state.power if state.power is not None else 'не распознана'}")
    print(
        "HP: "
        f"{state.vitals.hp_current}/{state.vitals.hp_max}"
        if state.vitals.hp_current is not None and state.vitals.hp_max is not None
        else "HP: не распознано"
    )
    print(
        "Энергия: "
        f"{state.vitals.energy_current}/{state.vitals.energy_max}"
        if state.vitals.energy_current is not None and state.vitals.energy_max is not None
        else "Энергия: не распознана"
    )
    print(f"Уровень: {state.progression.level if state.progression.level is not None else 'не распознан'}")
    print(f"Золото: {state.progression.gold if state.progression.gold is not None else 'не распознано'}")
    print(f"Профиль распознан частично: {'да' if state.is_profile_observed else 'нет'}")


async def run():
    if not ACCOUNTS:
        raise SystemExit("В .env не настроен ни один аккаунт (SESSION_NAME_1).")
    if not API_ID or not API_HASH:
        raise SystemExit("Заполни API_ID и API_HASH в .env.")

    print("Выбери аккаунт:")
    for index, account in enumerate(ACCOUNTS, start=1):
        print(f"{index}. {account['name']}")
    choice = await ask("Номер аккаунта (Enter — первый): ")
    if not choice:
        account = ACCOUNTS[0]
    elif choice.isdigit() and 1 <= int(choice) <= len(ACCOUNTS):
        account = ACCOUNTS[int(choice) - 1]
    else:
        print("Некорректный номер аккаунта.")
        return

    client = TelegramClient(account["session"], API_ID, API_HASH)
    await client.start(phone=account["phone"] or None)
    chat = GameChat(
        client,
        BOT_USERNAME,
        account["name"],
        account.get("allow_exhausted", False),
    )
    try:
        print(f"Подключён аккаунт: {account['name']}")
        print("Запрашиваю профиль командой /profile...")
        await chat.send("/profile")
        message = await chat.wait(
            lambda msg: "профиль охотника" in norm(msg.raw_text or "")
        )
        if message is None:
            print("Игра не вернула профиль за отведённое время.")
            return

        state = build_game_state(
            account=account["name"],
            profile_text=message.raw_text or "",
            source_message_id=message.id,
        )
        print_state(state)

        print("\n=== ИСХОДНЫЙ ТЕКСТ ПРОФИЛЯ ===")
        print(message.raw_text or "(пусто)")
        print("\nПроверка завершена. Никаких игровых действий не выполнялось.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(run())
