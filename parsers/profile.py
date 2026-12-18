"""Парсеры профиля охотника."""

import re

from parsers.text import to_int

NUM = r"([\d \u00a0]+)"

POWER_RE = re.compile(r"Мощь:\s*" + NUM)
HP_RE = re.compile(r"HP:\s*" + NUM + r"/\s*" + NUM)
ENERGY_RE = re.compile(r"⚡\uFE0F?\s*" + NUM + r"/\s*" + NUM)


def parse_power(text: str):
    m = POWER_RE.search(text or "")
    return to_int(m[1]) if m else None


def parse_hp(text: str):
    """(текущее, максимум) или None."""
    m = HP_RE.search(text or "")
    return (to_int(m[1]), to_int(m[2])) if m else None


def parse_energy(text: str):
    """(текущая, максимум) или None."""
    m = ENERGY_RE.search(text or "")
    return (to_int(m[1]), to_int(m[2])) if m else None
