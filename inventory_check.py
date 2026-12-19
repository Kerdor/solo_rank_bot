"""Безопасная ручная проверка чтения инвентаря на одном аккаунте.

Запускать отдельно от main.py: скрипт не запускает данжи и не меняет предметы.
Он открывает инвентарь, выбирает оружие и открывает первую карточку.
"""

import asyncio

from telethon import TelegramClient

from config import ACCOUNTS, API_HASH, API_ID, BOT_USERNAME
from inventory.parser import parse_inventory_page, parse_item_card
from telegram.chat import GameChat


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
        print("1/3 Открываю инвентарь...")
        message = await chat.inventory.open()
        page = parse_inventory_page(message.raw_text or "")
        print(
            f"Получен список: категория={page.category!r}, "
            f"предметов на странице={len(page.items)}, всего={page.total_items}"
        )

        print("2/3 Выбираю категорию «Оружие»...")
        message = await chat.inventory.select_category(message, "weapon")
        page = parse_inventory_page(message.raw_text or "")
        print(f"Оружие: найдено предметов={len(page.items)}")

        if not page.items:
            print("Проверка завершена: категория оружия пуста, карточку открыть нельзя.")
            return

        first = page.items[0]
        print(f"3/3 Открываю предмет №{first.index}: {first.name}...")
        card_message = await chat.inventory.open_item(message, first.index)
        card = parse_item_card(card_message)

        print("\n=== РЕЗУЛЬТАТ ===")
        print(f"Название: {card.name}")
        print(f"Тип: {card.item_type}")
        print(f"Редкость: {card.rarity}")
        print(f"Ранг: {card.rank}")
        print(f"Состояние: {'экипировано' if card.equipped else 'доступно' if card.equipped is False else 'не определено'}")
        print(f"ID предмета найден: {'да' if card.item_id else 'нет'}")
        print(f"Кнопки: {', '.join(card.actions) or 'не найдены'}")
        print(f"Бонусы: {card.stats.bonuses}")
        print(f"Мощность: {card.stats.power_before} -> {card.stats.power_after}")
        print(f"Прочность: {card.stats.durability_current}/{card.stats.durability_max}")
        print("\nПроверка чтения завершена. Экипировка, продажа и улучшение не выполнялись.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(run_check())
