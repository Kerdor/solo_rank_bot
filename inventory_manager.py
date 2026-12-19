"""Интерактивное ручное управление экипировкой через консоль.

Запускать отдельно от main.py. Скрипт не продаёт и не улучшает предметы.
"""
import asyncio

from telethon import TelegramClient

from config import ACCOUNTS, API_HASH, API_ID, BOT_USERNAME
from inventory.manager import InventoryError
from inventory.parser import (
    is_inventory_list,
    parse_inventory_page,
    parse_item_card,
)
from telegram.chat import GameChat


CATEGORIES = {
    "1": ("Оружие", "weapon"),
    "2": ("Броня", "armor"),
    "3": ("Аксессуары", "accessory"),
    "4": ("Экипировка", "equipped"),
}


async def ask(prompt: str) -> str:
    """Не блокирует обработчик Telegram-событий во время ввода пользователя."""
    return (await asyncio.to_thread(input, prompt)).strip()


def print_card(card):
    state = (
        "Экипировано" if card.equipped is True
        else "Не экипировано" if card.equipped is False
        else "Не удалось определить"
    )
    print(f"\n=== {card.name} ===")
    print(f"Тип: {card.item_type or '—'} | Ранг: {card.rank or '—'}")
    print(f"Редкость: {card.rarity or '—'} | Требуемый уровень: {card.required_level or '—'}")
    print(f"Состояние: {state}")
    if card.stats.bonuses:
        print("Бонусы: " + ", ".join(
            f"{name} {value:+d}" for name, value in card.stats.bonuses.items()
        ))
    if card.stats.power_before is not None:
        power = card.stats.power_before
        if card.stats.power_after is not None:
            power = f"{power} → {card.stats.power_after}"
        print(f"Мощность: {power}")
    if card.stats.enhancement is not None:
        print(f"Заточка: {card.stats.enhancement:+d}")
    if card.stats.durability_current is not None:
        print(
            f"Прочность: {card.stats.durability_current}/"
            f"{card.stats.durability_max}"
        )
    if card.actions:
        print("Доступные действия: " + ", ".join(card.actions))


def print_items(message):
    page = parse_inventory_page(message.raw_text or "")
    print(f"\n=== {page.category or 'Инвентарь'} ===")
    if not page.items:
        print("В этой категории предметов нет.")
        return page
    for item in page.items:
        state = " [ЭКИПИРОВАНО]" if item.equipped else ""
        power = f" | GS {item.power}" if item.power is not None else ""
        level = f" | Ур. {item.required_level}" if item.required_level else ""
        print(f"{item.index}. {item.name}{state}{power}{level}")
    if page.page and page.pages and page.pages > 1:
        print(f"Страница {page.page}/{page.pages}; переход между страницами пока не реализован.")
    return page


async def reopen_after_change(chat, result, item_name):
    """Если игра вернула список, заново открывает однозначно найденный предмет."""
    if not is_inventory_list(result):
        return result
    page = parse_inventory_page(result.raw_text or "")
    matches = [item for item in page.items if item.name == item_name]
    if len(matches) != 1:
        raise InventoryError(
            f"После действия найдено предметов «{item_name}»: {len(matches)}. "
            "Не могу безопасно выбрать нужный экземпляр."
        )
    return await chat.inventory.open_item(result, matches[0].index)


async def back_to_list(chat, card_message):
    card = parse_item_card(card_message)
    back = next(
        (label for label in card.actions if "назад" in label.casefold()),
        None,
    )
    if back is None:
        raise InventoryError("В карточке нет кнопки возврата к списку.")
    if not await chat.click(card_message, back):
        raise InventoryError("Не удалось вернуться к списку.")
    result = await chat.wait(
        is_inventory_list,
        after_id=card_message.id,
        allow_edit_id=card_message.id,
        previous_text=card_message.raw_text or "",
    )
    if result is None:
        raise InventoryError("Игра не вернула список предметов.")
    return result


async def manage_category(chat, category_label, category_key):
    message = await chat.inventory.open()
    message = await chat.inventory.select_category(message, category_key)

    while True:
        page = print_items(message)
        if not page.items:
            await ask("\nEnter — вернуться к категориям...")
            return

        choice = await ask("\nНомер предмета, 0 — категории, q — выход: ")
        if choice.casefold() == "q":
            return
        if choice == "0":
            return
        if not choice.isdigit() or not any(item.index == int(choice) for item in page.items):
            print("Такого номера нет на текущей странице.")
            continue

        card_message = await chat.inventory.open_item(message, int(choice))
        while True:
            card = parse_item_card(card_message)
            print_card(card)
            action = await ask("\n[E] Экипировать/снять  [B] Назад к списку  [Q] Выход: ")
            if action.casefold() == "q":
                return
            if action.casefold() == "b":
                message = await back_to_list(chat, card_message)
                break
            if action.casefold() != "e":
                print("Неизвестная команда.")
                continue
            if card.equipped is None:
                print("Состояние экипировки не распознано; действие отменено.")
                continue

            desired = not card.equipped
            verb = "снять" if card.equipped else "экипировать"
            confirm = await ask(f"Точно {verb} «{card.name}»? [y/N]: ")
            if confirm.casefold() not in {"y", "yes", "д", "да"}:
                print("Отменено.")
                continue

            try:
                result = await chat.inventory.set_equipped(card_message, desired)
                card_message = await reopen_after_change(chat, result, card.name)
                verified = parse_item_card(card_message)
                if verified.equipped is not desired:
                    raise InventoryError("Состояние после действия не совпало с ожидаемым.")
                print("Готово: изменение подтверждено игрой.")
            except InventoryError as exc:
                print(f"Не удалось подтвердить действие: {exc}")
                print("Повторно открой категорию, чтобы проверить фактическое состояние.")
                return


async def run():
    if not ACCOUNTS:
        raise SystemExit("В .env не настроен ни один аккаунт (SESSION_NAME_1).")
    if not API_ID or not API_HASH:
        raise SystemExit("Заполни API_ID и API_HASH в .env.")

    print("Выбери аккаунт:")
    for index, account in enumerate(ACCOUNTS, start=1):
        print(f"{index}. {account['name']}")
    account_choice = await ask("Номер аккаунта (Enter — первый): ")
    if not account_choice:
        account = ACCOUNTS[0]
    elif account_choice.isdigit() and 1 <= int(account_choice) <= len(ACCOUNTS):
        account = ACCOUNTS[int(account_choice) - 1]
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
        action_gap=(3.0, 5.0),  # быстрее только для ручного управления инвентарём
    )
    try:
        print(f"Подключён аккаунт: {account['name']}")
        while True:
            print("\n=== УПРАВЛЕНИЕ ЭКИПИРОВКОЙ ===")
            for key, (label, _) in CATEGORIES.items():
                print(f"{key}. {label}")
            print("Q. Выход")
            choice = await ask("Категория: ")
            if choice.casefold() == "q":
                break
            if choice not in CATEGORIES:
                print("Неизвестная категория.")
                continue
            label, category = CATEGORIES[choice]
            try:
                await manage_category(chat, label, category)
            except InventoryError as exc:
                print(f"Ошибка инвентаря: {exc}")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(run())
