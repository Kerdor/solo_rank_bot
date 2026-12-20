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
    """Управляет инвентарём через кнопки текущих Telegram-сообщений."""

    def __init__(self, chat):
        self.chat = chat
        self.trade_mode = False

    async def _wait(self, *args, **kwargs):
        if self.trade_mode:
            return await self.chat.wait_trade(*args, **kwargs)
        return await self.chat.wait(*args, **kwargs)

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

    async def list_category_all(self, inventory_message):
        """Возвращает все предметы категории с номером страницы и количеством в стеке.

        Если игра сообщает о нескольких страницах, но пагинацию нельзя надёжно
        разобрать или пройти, завершаемся ошибкой вместо тихой передачи только
        первой страницы.
        """
        from inventory.parser import parse_inventory_page

        result = []
        current = inventory_message
        page = parse_inventory_page(current.raw_text or "")
        if page.page is None or page.pages is None:
            if page.total_items is not None and page.total_items > len(page.items):
                raise InventoryError(
                    "В инвентаре несколько предметов, но номер страницы не распознан"
                )
            return [(1, item) for item in page.items]

        if page.page < 1 or page.pages < page.page:
            raise InventoryError("Игра вернула некорректный номер страницы инвентаря")

        result.extend((page.page, item) for item in page.items)
        while page.page < page.pages:
            previous_page = page.page
            previous_text = current.raw_text or ""
            if not await self.chat.click(current, "➡️"):
                raise InventoryError(
                    f"Не найдена кнопка следующей страницы после {previous_page}"
                )
            expected_page = previous_page + 1
            updated = await self.chat.wait(
                lambda msg: (
                    is_inventory_list(msg)
                    and parse_inventory_page(msg.raw_text or "").page == expected_page
                ),
                after_id=current.id,
                allow_edit_id=current.id,
                previous_text=previous_text,
            )
            if updated is None:
                raise InventoryError(
                    f"Не удалось открыть страницу материалов {expected_page}"
                )
            current = updated
            page = parse_inventory_page(current.raw_text or "")
            result.extend((page.page, item) for item in page.items)

        if page.total_items is not None and len(result) < page.total_items:
            raise InventoryError(
                f"Разобрано {len(result)} предметов из {page.total_items}; "
                "передачу нельзя продолжать с неполным списком"
            )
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
        """Экипирует/снимает конкретный экземпляр и проверяет его UUID после действия.

        Игра может ответить обновлённой карточкой или вернуться к списку.
        Во втором случае повторно открываем одноимённые предметы и сверяем UUID,
        поэтому одинаковые названия не приводят к подтверждению чужого предмета.
        """
        card = parse_item_card(card_message)
        if card.equipped is None:
            raise InventoryError("В карточке не удалось определить состояние экипировки")
        if card.item_id is None:
            raise InventoryError("В callback карточки не найден ID предмета")
        if card.equipped == equipped:
            return card_message

        action = "👕 Снять" if not equipped else "Экипировать"

        # Новый формат pn: содержит одноразовые токены кнопок, а не ID
        # экземпляра. Игра может обновить карточку или закрыть её и показать
        # изменённый список. Во втором случае подтверждаем только уникальное
        # совпадение по названию и состоянию; дубликаты считаем неоднозначными.
        if card.item_id.startswith("pn:"):
            if action not in card.actions:
                raise InventoryError(f"В карточке нет действия «{action}»")
            if not await self.chat.click(card_message, action):
                raise InventoryError(f"Не удалось нажать «{action}»")
            result = await self.chat.wait(
                lambda msg: is_item_card(msg) or is_inventory_list(msg),
                after_id=card_message.id,
                allow_edit_id=card_message.id,
                previous_text=card_message.raw_text or "",
            )
            if result is None:
                raise InventoryError(
                    "После действия pn: игра не вернула обновлённую карточку "
                    "или список инвентаря; результат не подтверждён"
                )
            if is_item_card(result):
                updated = parse_item_card(result)
                if updated.name != card.name or updated.equipped is not equipped:
                    raise InventoryError(
                        f"Игра не подтвердила изменение экипировки предмета «{card.name}»"
                    )
                return result

            page = parse_inventory_page(result.raw_text or "")
            candidates = [item for item in page.items if item.name == card.name]
            if len(candidates) != 1:
                raise InventoryError(
                    f"После действия найдено совпадений «{card.name}»: {len(candidates)}; "
                    "нельзя однозначно подтвердить нужный экземпляр"
                )
            if candidates[0].equipped is not equipped:
                raise InventoryError(
                    f"Список обновился, но состояние экипировки «{card.name}» "
                    "не соответствует ожидаемому"
                )
            return result
        if action not in card.actions:
            raise InventoryError(f"В карточке нет действия «{action}»")
        if not await self.chat.click(card_message, action):
            raise InventoryError(f"Не удалось нажать «{action}»")

        result = await self.chat.wait(
            lambda msg: is_item_card(msg) or is_inventory_list(msg),
            after_id=card_message.id,
            allow_edit_id=card_message.id,
            previous_text=card_message.raw_text or "",
        )
        if result is None:
            raise InventoryError("После изменения экипировки игра не подтвердила результат")

        if is_item_card(result):
            updated = parse_item_card(result)
            if updated.item_id != card.item_id or updated.equipped is not equipped:
                raise InventoryError(
                    f"Игра не подтвердила экипировку предмета «{card.name}»"
                )
            return result

        page = parse_inventory_page(result.raw_text or "")
        candidates = [item for item in page.items if item.name == card.name]
        if not candidates:
            raise InventoryError(
                f"После действия предмет «{card.name}» не найден в списке"
            )

        # В списке нет UUID. Открываем одноимённые экземпляры и ищем именно
        # тот, чья callback-кнопка содержит ID исходной карточки.
        for candidate in candidates:
            candidate_card = await self.open_item(result, candidate.index)
            verified = parse_item_card(candidate_card)
            if verified.item_id == card.item_id:
                if verified.equipped is not equipped:
                    raise InventoryError(
                        f"Предмет «{card.name}» найден, но состояние экипировки не изменилось"
                    )
                return candidate_card

            if not await self.chat.click(candidate_card, "🔙 Назад"):
                raise InventoryError("Не удалось вернуться к списку предметов для проверки")
            result = await self.chat.wait(
                is_inventory_list,
                after_id=candidate_card.id,
                allow_edit_id=candidate_card.id,
                previous_text=candidate_card.raw_text or "",
            )
            if result is None:
                raise InventoryError("Не удалось вернуться к списку предметов")

        raise InventoryError(
            f"Не удалось найти исходный экземпляр «{card.name}» по его ID после действия"
        )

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
