"""Живая проверка снятия и повторной экипировки одного предмета.

Запускать отдельно от main.py. Скрипт изменяет экипировку только у
«Ржавого кинжала»: снимает его, проверяет карточку и надевает обратно.
"""

import asyncio

from telethon import TelegramClient

from config import ACCOUNTS, API_HASH, API_ID, BOT_USERNAME
from inventory.parser import parse_inventory_page, parse_item_card
from telegram.chat import GameChat


TARGET_NAME = "Ржавый кинжал"


async def run_check():
    if not ACCOUNTS:
        raise SystemExit("В .env не настроен ни один аккаунт (SESSION_NAME_1).")

    account = ACCOUNTS[0]
    client = TelegramClient(account["session"], API_ID, API_HASH)
    await client.start(phone=account["phone"] or None)
    chat = GameChat(
        client,
        BOT_USERNAME,
        account["name"],
        account.get("allow_exhausted", False),
    )

    try:
        print(f"Аккаунт: {account['name']}")
        print("Открываю инвентарь...")
        message = await chat.inventory.open()
        message = await chat.inventory.select_category(message, "weapon")
        page = parse_inventory_page(message.raw_text or "")

        target = next((item for item in page.items if item.name == TARGET_NAME), None)
        if target is None:
            raise RuntimeError(f"В категории «Оружие» не найден «{TARGET_NAME}».")

        print(f"Открываю «{TARGET_NAME}», позиция №{target.index}...")
        card_message = await chat.inventory.open_item(message, target.index)
        card = parse_item_card(card_message)

        print(f"Состояние до проверки: {card.equipped}")
        print(f"Формат callback: {'pn' if (card.item_id or '').startswith('pn:') else 'другой'}")
        if card.equipped is not True:
            raise RuntimeError(
                "Тест остановлен: кинжал не экипирован. "
                "Скрипт ожидает экипированный предмет и не будет менять неизвестное состояние."
            )
        if not (card.item_id or "").startswith("pn:"):
            raise RuntimeError(
                "Тест остановлен: карточка не использует ожидаемый формат callback pn:."
            )

        print("1/2 Снимаю кинжал...")
        card_message = await chat.inventory.set_equipped(card_message, False)
        card = parse_item_card(card_message)
        if card.equipped is not False:
            raise RuntimeError("Снятие не подтверждено. Повторная экипировка не выполняется.")
        print("Снятие подтверждено.")

        print("2/2 Надеваю кинжал обратно...")
        card_message = await chat.inventory.set_equipped(card_message, True)
        card = parse_item_card(card_message)
        if card.equipped is not True:
            raise RuntimeError("Повторная экипировка не подтверждена.")
        print("Повторная экипировка подтверждена.")
        print("Проверка завершена: кинжал снова экипирован.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(run_check())
