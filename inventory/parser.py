"""Разбор экранов инвентаря и карточек предметов."""

import re

from inventory.models import (
    InventoryCategory,
    InventoryItem,
    InventoryPage,
    ItemCard,
    ItemStats,
)

_CATEGORY_LABELS = {
    InventoryCategory.ALL: ("Все",),
    InventoryCategory.WEAPON: ("Оружие",),
    InventoryCategory.ARMOR: ("Броня",),
    InventoryCategory.ACCESSORY: ("Акс.", "Аксессуары"),
    InventoryCategory.EQUIPPED: ("Экип.", "Экипировано"),
    InventoryCategory.FAVORITE: ("Избр.", "Избранное"),
    InventoryCategory.CONSUMABLE: ("Расходники",),
    InventoryCategory.MATERIAL: ("Материалы",),
}

_ITEM_LINE = re.compile(r"^\\s*(\\d+)\\.\\s*(.*?)\\s*$")
_QUANTITY = re.compile(r"\\s+x(\\d+)\\b", re.IGNORECASE)
_POWER = re.compile(r"\\bGS\\s*(\\d+)", re.IGNORECASE)
_LEVEL = re.compile(r"\\[Ур\\.\\s*([^\\]]+)\\]")
_BONUS = re.compile(r"([А-ЯЁA-Za-z][А-ЯЁа-яёA-Za-z ]*?)\\s*([+-]\\d+)")
_UUID = re.compile(
    r"(?i)(?<![0-9a-f])([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?![0-9a-f])"
)


def category_button_labels(category: InventoryCategory | str) -> tuple[str, ...]:
    try:
        key = category if isinstance(category, InventoryCategory) else InventoryCategory(category)
    except ValueError as exc:
        raise ValueError(f"Неизвестная категория инвентаря: {category}") from exc
    return _CATEGORY_LABELS[key]


def _clean_item_name(label: str) -> str:
    name = re.sub(r"^(?:⚪|🟢|🔵|🟣|🟠|🔴)\\s*\\[[^\\]]+\\]\\s*", "", label)
    name = re.sub(r"^(?:⚔️?|🛡|💍|🧪|🧩)\\s*", "", name)
    name = re.sub(r"\\s*\\|\\s*экипировано\\b", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\\s*\\|\\s*GS\\s*\\d+.*$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\\s*\\[Ур\\.\\s*[^\\]]+\\]", "", name)
    name = _QUANTITY.sub("", name)
    return name.strip(" |")


def parse_inventory_page(text: str) -> InventoryPage:
    """Разбирает список предметов; индексы соответствуют цифровым кнопкам игры."""
    category_match = re.search(r"Категория:\\s*([^\\n]+)", text, re.IGNORECASE)
    total_match = re.search(r"Всего предметов:\\s*(\\d+)", text, re.IGNORECASE)
    page_match = re.search(r"Страница:\\s*(\\d+)\\s*/\\s*(\\d+)", text, re.IGNORECASE)

    items = []
    for line in text.splitlines():
        match = _ITEM_LINE.match(line)
        if not match:
            continue
        index, raw_label = int(match.group(1)), match.group(2)
        name = _clean_item_name(raw_label)
        if not name:
            continue
        rank_match = re.search(r"\\[([A-Z])\\]", raw_label)
        power_match = _POWER.search(raw_label)
        level_match = _LEVEL.search(raw_label)
        quantity_match = _QUANTITY.search(raw_label)
        items.append(InventoryItem(
            index=index,
            name=name,
            raw_label=raw_label,
            rank=rank_match.group(1) if rank_match else None,
            equipped=bool(re.search(r"\\|\\s*экипировано\\b", raw_label, re.IGNORECASE)),
            power=int(power_match.group(1)) if power_match else None,
            required_level=level_match.group(1) if level_match else None,
            quantity=int(quantity_match.group(1)) if quantity_match else None,
        ))

    return InventoryPage(
        category=category_match.group(1).strip() if category_match else None,
        total_items=int(total_match.group(1)) if total_match else None,
        page=int(page_match.group(1)) if page_match else None,
        pages=int(page_match.group(2)) if page_match else None,
        items=items,
    )


def _button_data(button) -> bytes | None:
    raw = getattr(button, "button", button)
    data = getattr(raw, "data", None)
    if isinstance(data, bytes):
        return data
    return None


def _item_id_from_buttons(msg) -> str | None:
    """Извлекает ID старого inv: или маркер нового pn callback."""
    buttons = [
        button
        for row in (getattr(msg, "buttons", None) or [])
        for button in row
    ]
    for button in buttons:
        data = _button_data(button)
        if not data:
            continue
        decoded = data.decode("utf-8", errors="ignore")
        if decoded.startswith("inv:"):
            match = _UUID.search(decoded)
            if match:
                return match.group(1).lower()

    for button in buttons:
        data = _button_data(button)
        label = (getattr(button, "text", None) or "").strip()
        if data and data.startswith(b"pn:") and label in {"Экипировать", "👕 Снять"}:
            return "pn:" + data.decode("utf-8", errors="ignore")[3:]
    return None


def _parse_bonuses(text: str) -> dict[str, int]:
    """Бонусы в карточке игры могут находиться на строке после заголовка."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if "Бонусы характеристик:" not in line:
            continue
        section = [line.split("Бонусы характеристик:", 1)[1]]
        for following in lines[index + 1:]:
            if not following.strip():
                break
            section.append(following)
        return {
            stat.strip(): int(value)
            for stat, value in _BONUS.findall(" ".join(section))
        }
    return {}


def parse_item_card(msg) -> ItemCard:
    """Разбирает карточку предмета и извлекает callback-идентификатор."""
    text = getattr(msg, "raw_text", None) or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    name = lines[0] if lines else ""

    rarity_match = re.search(r"Редкость:\\s*([^|\\n]+)", text, re.IGNORECASE)
    type_match = re.search(r"Тип:\\s*([^|\\n]+)", text, re.IGNORECASE)
    rank_match = re.search(r"Ранг:\\s*([^|\\n]+)", text, re.IGNORECASE)
    level_match = re.search(r"Требуемый уровень:\\s*([^|\\n]+)", text, re.IGNORECASE)
    status_match = re.search(r"Статус:\\s*([^\\n]+)", text, re.IGNORECASE)

    enhancement_match = re.search(r"Заточка:\\s*([+-]?\\d+)", text, re.IGNORECASE)
    power_match = re.search(r"Мощность:\\s*(\\d+)\\s*→\\s*(\\d+)", text, re.IGNORECASE)
    durability_match = re.search(r"Прочность:\\s*(\\d+)\\s*/\\s*(\\d+)", text, re.IGNORECASE)
    sell_match = re.search(r"Продажа Системе:\\s*(\\d+)\\s*g", text, re.IGNORECASE)

    actions = []
    for row in (getattr(msg, "buttons", None) or []):
        for button in row:
            label = getattr(button, "text", None)
            if label:
                actions.append(label)

    status = status_match.group(1).strip().lower() if status_match else ""
    return ItemCard(
        name=name,
        rarity=rarity_match.group(1).strip() if rarity_match else None,
        item_type=type_match.group(1).strip() if type_match else None,
        rank=rank_match.group(1).strip() if rank_match else None,
        required_level=level_match.group(1).strip() if level_match else None,
        equipped=("экипировано" in status) if status_match else None,
        item_id=_item_id_from_buttons(msg),
        actions=tuple(actions),
        stats=ItemStats(
            bonuses=_parse_bonuses(text),
            enhancement=int(enhancement_match.group(1)) if enhancement_match else None,
            power_before=int(power_match.group(1)) if power_match else None,
            power_after=int(power_match.group(2)) if power_match else None,
            durability_current=int(durability_match.group(1)) if durability_match else None,
            durability_max=int(durability_match.group(2)) if durability_match else None,
            sell_value=int(sell_match.group(1)) if sell_match else None,
        ),
    )


def is_inventory_home(msg) -> bool:
    """Главный экран инвентаря: сводка хранилища и кнопки категорий."""
    text = getattr(msg, "raw_text", None) or ""
    return "Инвентарь Системы" in text and "Сводка хранилища:" in text


def is_inventory_list(msg) -> bool:
    """Список предметов внутри выбранной категории."""
    text = getattr(msg, "raw_text", None) or ""
    return "Инвентарь Системы" in text and "Всего предметов:" in text


def is_item_card(msg) -> bool:
    text = getattr(msg, "raw_text", None) or ""
    return "Тип:" in text and "Статус:" in text and "Инвентарь Системы" not in text
