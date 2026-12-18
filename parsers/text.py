"""Мелкие помощники для разбора текста."""

import re


def norm(s) -> str:
    """Нижний регистр, ё → е — для сравнения фраз."""
    return (s or "").lower().replace("ё", "е")


def to_int(s: str) -> int:
    """'2 830' или '2\u00a0830' → 2830."""
    return int(re.sub(r"\D", "", s))
