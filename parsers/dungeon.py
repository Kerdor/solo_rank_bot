"""Парсеры радара врат и выбора сложности."""

import re

from parsers.text import to_int

NUM = r"([\d \u00a0]+)"

ENTRY_START_RE = re.compile(r"^\s*(\d+)\.\s+(.+?)\s*$")
RANK_RE = re.compile(r"Ранг:\s*([A-Za-zА-Яа-я]+)")
DEF_RE = re.compile(r"DEF:\s*" + NUM)
ENTRY_ENERGY_RE = re.compile(r"Вход:\s*" + NUM + r"\s*EN")
EFFECTIVE_POWER_RE = re.compile(r"Эффективная мощность:\s*" + NUM)
SAFE_POWER_RE = re.compile(r"безопасная мощность:\s*" + NUM)
ETA_RE = re.compile(r"Отч[её]т будет готов через\s*(\d+)\s*мин")

DIFFICULTIES = ("Обычная", "Сложная", "Кошмар")


def parse_dungeons(text: str):
    """Список врат: [{idx, name, rank, def, energy}]."""
    entries, cur = [], None
    for line in text.splitlines():
        m = ENTRY_START_RE.match(line)
        if m:
            cur = {"idx": int(m[1]), "name": m[2], "rank": None, "def": None, "energy": None}
            entries.append(cur)
            continue
        if cur is None:
            continue
        if cur["rank"] is None and (m := RANK_RE.search(line)):
            cur["rank"] = m[1]
        if cur["def"] is None and (m := DEF_RE.search(line)):
            cur["def"] = to_int(m[1])
        if cur["energy"] is None and (m := ENTRY_ENERGY_RE.search(line)):
            cur["energy"] = to_int(m[1])
    entries = [e for e in entries if e["def"] is not None]
    if not entries:
        raise ValueError(f"Не смог распарсить список врат:\n{text}")
    return entries


def parse_effective_power(text: str):
    m = EFFECTIVE_POWER_RE.search(text)
    return to_int(m[1]) if m else None


def parse_difficulties(text: str) -> dict:
    """{'Обычная': 636, 'Сложная': 858, ...} — безопасная мощность каждой сложности."""
    levels, cur = {}, None
    for line in text.splitlines():
        s = line.strip()
        if s in DIFFICULTIES:
            cur = s
            continue
        m = SAFE_POWER_RE.search(s)
        if m and cur:
            levels[cur] = to_int(m[1])
    return levels


def parse_eta_minutes(text: str):
    m = ETA_RE.search(text)
    return int(m[1]) if m else None
