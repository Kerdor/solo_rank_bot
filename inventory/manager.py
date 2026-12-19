"""Высокоуровневые операции над уже открытым экраном инвентаря."""

from inventory.models import InventoryCategory
from inventory.parser import (
    category_button_labels,
    is_inventory_home,
    is_inventory_list,
    is_item_card,
    parse_inventory_page,
    parse_item_card,
)


class InventoryError(RuntimeError):
    """Игра вернула неожиданный экран или не подтвердила действие."""


class InventoryManager:
    """Управляет инвентарём через кнопки текущих Telegram-сообщений.

    Менеджер не открывает инвентарь самостоятельно: команда/кнопка входа в него
    пока не подтверждена захватом. Передавай сюда актуальное сообщение инвентаря.
    """

    def __init__(self, chat):
        self.chat = chat

    async def open(self):
        """Открывает главный экран инвентаря; категорию выбирает отдельный метод."""
        await self.chat.send("/inventory")
        result = await self.chat.wait(is_inventory_home)
        if result is None:
            raise InventoryError("Игра не открыла главный экран инвентаря после /inventory")
        return result

    async def select_category(self, inventory_message, category: InventoryCategory | str):
        labels = category_button_labels(category)
        clicked = False
        for label in labels:
            if await self.chat.click(inventory_message, label):
                clicked = True
                break
        if not clicked:
            raise InventoryError(f"Не найдена кнопка категории: {labels[0]}")

        result = await self.chat.wait(is_inventory_list)
        if result is None:
            raise InventoryError("Игра не вернула список после выбора категории")
        return result

    async def open_item(self, inventory_message, index: int):
        page = parse_inventory_page(inventory_message.raw_text or "")
        if not any(item.index == index for item in page.items):
            raise InventoryError(f"В текущем списке нет предмета с номером {index}")

        if not await self.chat.click(inventory_message, str(index)):
            raise InventoryError(f"Не удалось открыть предмет №{index}")

        card = await self.chat.wait(is_item_card)
        if card is None:
            raise InventoryError("Игра не вернула карточку предмета")
        parsed = parse_item_card(card)
        if not parsed.name:
            raise InventoryError("Карточка предмета пришла без названия")
        return card

    async def inspect(self, inventory_message, index: int):
        """Открывает предмет и возвращает разобранную карточку."""
        card_message = await self.open_item(inventory_message, index)
        return parse_item_card(card_message)

    async def set_equipped(self, card_message, equipped: bool):
        """Экипирует/снимает предмет по состоянию карточки и возвращает ответ игры."""
        card = parse_item_card(card_message)
        if card.equipped is None:
            raise InventoryError("В карточке не удалось определить состояние экипировки")
        if card.item_id is None:
            raise InventoryError("В callback карточки не найден ID предмета")
        if card.equipped == equipped:
            return card_message

        action = "👕 Снять" if not equipped else "Экипировать"
        if not await self.chat.click(card_message, action):
            raise InventoryError(f"В карточке нет действия «{action}»")

        result = await self.chat.wait(is_inventory_list)
        if result is None:
            raise InventoryError("После изменения экипировки игра не вернула список")
        page = parse_inventory_page(result.raw_text or "")
        candidates = [item for item in page.items if item.name == card.name]
        # В списке нет UUID, поэтому для снятия проверяем, что среди предметов
        # с тем же названием больше не осталось экипированного экземпляра.
        verified = (
            any(item.equipped for item in candidates)
            if equipped
            else bool(candidates) and not any(item.equipped for item in candidates)
        )
        if not verified:
            raise InventoryError(
                f"Игра не подтвердила изменение экипировки предмета «{card.name}»"
            )
        return result

    async def execute_action(self, card_message, action: str, expected=None):
        """Выполняет доступное действие по точной подписи кнопки карточки."""
        card = parse_item_card(card_message)
        if action not in card.actions:
            raise InventoryError(f"Действие «{action}» недоступно для «{card.name}»")
        if not await self.chat.click(card_message, action):
            raise InventoryError(f"Не удалось нажать «{action}»")
        if expected is None:
            return await self.chat.wait()
        result = await self.chat.wait(expected)
        if result is None:
            raise InventoryError(f"Не получено ожидаемое подтверждение после «{action}»")
        return result
