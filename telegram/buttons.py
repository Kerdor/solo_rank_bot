"""Поиск inline-кнопок в сообщении (без зависимостей от Telethon)."""

from parsers.text import norm


def _flat(msg):
    return [b for row in (getattr(msg, "buttons", None) or []) for b in row]


def button_texts(msg):
    return [b.text for b in _flat(msg)]


def _button_key(text):
    """Ключ кнопки без пробелов, пунктуации и эмодзи."""
    return "".join(char for char in norm(text) if char.isalnum())


def find_button(msg, text):
    """Ищет кнопку по словам; эмодзи и прочие символы в её подписи игнорируются."""
    buttons = _flat(msg)
    # Навигационные кнопки могут состоять только из эмодзи (например, ➡️).
    for button in buttons:
        if (button.text or "").strip() == text.strip():
            return button
    target = _button_key(text)
    if not target:
        return None
    for button in buttons:
        if _button_key(button.text) == target:
            return button
    for button in buttons:
        if target in _button_key(button.text):
            return button
    return None
