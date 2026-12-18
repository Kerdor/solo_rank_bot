"""Выбор врат и сложности по мощности."""


def is_safe(dungeon_def: int, power: int) -> bool:
    """Безопасная мощность в игре = DEF + 1, поэтому нужно DEF < мощность."""
    return dungeon_def < power


def choose_dungeon(entries, power, favorite_defs=None):
    """Приоритетные (по порядку) → иначе врата с максимальным DEF, безопасные по мощи. None — нет подходящих."""
    for fav in favorite_defs or []:
        for e in entries:
            if e["def"] == fav and is_safe(e["def"], power):
                return e
    safe = [e for e in entries if is_safe(e["def"], power)]
    return max(safe, key=lambda e: e["def"]) if safe else None


def choose_weakest(entries):
    """Самые слабые врата (минимальный DEF) — на случай, когда безопасных нет."""
    return min(entries, key=lambda e: e["def"])


def choose_difficulty(levels: dict, power):
    """Самая высокая сложность, безопасная мощность которой ≤ мощности. None — ни одна не подходит."""
    if power is None:
        return None
    ok = {name: safe for name, safe in levels.items() if safe <= power}
    return max(ok, key=ok.get) if ok else None