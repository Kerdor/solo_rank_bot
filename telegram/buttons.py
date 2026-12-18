"""Поиск inline-кнопок в сообщении (без зависимостей от Telethon)."""

from parsers.text import norm


def _flat(msg):
    return [b for row in (getattr(msg, "buttons", None) or []) for b in row]


def button_texts(msg):
    return [b.text for b in _flat(msg)]


def find_button(msg, text):
    """Сначала точное совпадение текста, потом вхождение (эмодзи в кнопке не мешают)."""
    target = " ".join(norm(text).split())
    buttons = _flat(msg)
    for b in buttons:
        if " ".join(norm(b.text).split()) == target:
            return b
    for b in buttons:
        if target in norm(b.text):
            return b
    return None
