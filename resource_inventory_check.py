"""Read-only диагностика категории «Материалы» на всех настроенных аккаунтах.

Запускать отдельно от main.py: скрипт только открывает инвентарь и ничего не меняет.
"""

import asyncio

from telethon import TelegramClient

from config import ACCOUNTS, API_HASH, API_ID, BOT_USERNAME
from economy.accounts import PRIMARY_ACCOUNT, TRADE_USERNAMES, validate_trade_accounts
from inventory.parser import parse_inventory_page
from telegram.chat import GameChat


async def inspect_account(account: dict) -> None:
    client = TelegramClient(account["session"], API_ID, API_HASH)
    await client.start(phone=account["phone"] or None)
    chat = GameChat(
        client,
        BOT_USERNAME,
        account["name"],
        account.get("allow_exhausted", False),
    )
    try:
        print("\\n" + "=" * 72)
        print(f"Аккаунт: {account['name']} ({TRADE_USERNAMES[account['name']]})")
        print(f"Роль: {'ОСНОВА' if account['name'] == PRIMARY_ACCOUNT else 'донор'}")
        home = await chat.inventory.open()
        materials = await chat.inventory.select_category(home, "materials")
        page = parse_inventory_page(materials.raw_text or "")
        print("\\n--- ТЕКСТ ЭКРАНА ---")
        print(materials.raw_text or "<пусто>")
        print("\\n--- РАЗБОР СТРАНИЦЫ ---")
        print(f"Категория: {page.category!r}")
        print(f"Предметов на странице: {len(page.items)}")
        print(f"Всего предметов: {page.total_items!r}")
        print(f"Страница: {page.page!r}/{page.pages!r}")
        for item in page.items:
            print(f"  #{item.index}: {item.name!r} | исходная строка: {item.raw_label!r}")
        print("\\n--- КНОПКИ ---")
        for row_index, row in enumerate(materials.buttons or [], 1):
            print(f"Ряд {row_index}: " + " | ".join(button.text for button in row))
    finally:
        await client.disconnect()


async def main() -> None:
    if not ACCOUNTS:
        raise SystemExit("В .env не настроен ни один аккаунт (SESSION_NAME_1).")
    names = [account["name"] for account in ACCOUNTS]
    validate_trade_accounts(names)
    print("Проверка только для чтения. main.py должен быть остановлен.")
    for account in ACCOUNTS:
        try:
            await inspect_account(account)
        except Exception as exc:
            print(f"\\nОШИБКА аккаунта {account['name']}: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
