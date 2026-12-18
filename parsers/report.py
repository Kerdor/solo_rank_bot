"""Парсер отчёта о данже."""

import re

from parsers.text import to_int

HP_AFTER_RE = re.compile(r"Здоровье:\\s*([\\d \\u00a0]+)/\\s*([\\d \\u00a0]+)")
LOCATION_RE = re.compile(r"^\\s*📍\\s*(.+?)\\s*\\[([A-Za-zА-Яа-яЁё]+)\\]\\s*$", re.MULTILINE)
ITEM_RE = re.compile(r"^\\s*(?:[•·▪▫\\-]\\s*)?(.+?)\\s*[xх×]\\s*(\\d+)\\s*$", re.IGNORECASE)
NOTHING_VALUABLE_RE = re.compile(r"ничего\\s+ценного", re.IGNORECASE)

NON_LOOT_NAMES = {
    "xp", "опыт", "золото", "gold", "материалы", "редкий дроп",
    "получено", "добыча", "награды", "предметы",
}


def _parse_loot(text: str) -> dict:
    """Извлекает строки с явным количеством предмета, например «Паутина x4»."""
    loot = {}
    for line in text.splitlines():
        match = ITEM_RE.match(line)
        if not match:
            continue
        name = match[1].strip()
        name = re.sub(r"^(?:добыча|предметы)\\s*:\\s*", "", name, flags=re.IGNORECASE)
        name = name.strip(":： ")
        name = re.sub(r"^[^\\wА-Яа-яЁё]+", "", name).strip()
        if not name or name.casefold() in NON_LOOT_NAMES:
            continue
        quantity = int(match[2])
        if quantity > 0:
            loot[name] = loot.get(name, 0) + quantity
    return loot


def parse_report(text: str) -> dict:
    """Возвращает результат, HP, название/ранг данжа и найденные предметы."""
    if "ПОБЕДА" in text:
        result = "ПОБЕДА"
    elif "ПОРАЖЕНИЕ" in text:
        result = "ПОРАЖЕНИЕ"
    else:
        result = "?"

    hp_match = HP_AFTER_RE.search(text)
    hp = (to_int(hp_match[1]), to_int(hp_match[2])) if hp_match else None
    location_match = LOCATION_RE.search(text)
    loot = _parse_loot(text)
    return {
        "result": result,
        "hp": hp,
        "dungeon_name": location_match[1].strip() if location_match else None,
        "rank": location_match[2] if location_match else None,
        "loot": loot,
        "empty_loot": bool(NOTHING_VALUABLE_RE.search(text)) and not loot,
    }
