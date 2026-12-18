"""Парсер отчёта о данже."""

import re

from parsers.text import to_int

HP_AFTER_RE = re.compile(r"Здоровье:\s*([\d \u00a0]+)/\s*([\d \u00a0]+)")


def parse_report(text: str) -> dict:
    """{'result': 'ПОБЕДА'|'ПОРАЖЕНИЕ'|'?', 'hp': (cur, max) | None}."""
    if "ПОБЕДА" in text:
        result = "ПОБЕДА"
    elif "ПОРАЖЕНИЕ" in text:
        result = "ПОРАЖЕНИЕ"
    else:
        result = "?"
    m = HP_AFTER_RE.search(text)
    hp = (to_int(m[1]), to_int(m[2])) if m else None
    return {"result": result, "hp": hp}
