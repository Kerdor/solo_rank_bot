"""Маркеры и классификация сообщений игры (все маркеры — в нормализованном виде: нижний регистр, ё → е)."""

from parsers.text import norm

DAILY_NOTICE_MARKER = "ежедневный квест"

ENERGY_RESTORED_MARKER = "энергия восстановлена"
HEAL_EMPTY_MARKER = "лечебный предмет не найден"
TOO_MANY_COMMANDS_MARKER = "слишком много команд"

EXHAUSTION_BUTTON = "Войти в истощении"
RISK_ENTRY_BUTTON = "Войти с риском"


def classify(text: str) -> str:
    """Тип сообщения игры при заходе в данж."""
    t = norm(text)
    if "радар врат уже открыт" in t:
        return "radar_open"
    if "низкое hp" in t:            # раньше энергии: бывает «Недостаточно энергии и низкое HP»
        return "low_hp"
    if "недостаточно энергии" in t:
        return "low_energy"
    if "радар врат активирован" in t:
        return "radar"
    # Отдельное подтверждение входа в данж, если мощи недостаточно для безопасного прохода.
    if "безопасная мощность" in t and "продолжить?" in t and (
        "риск:" in t or "гарантии победы нет" in t
    ):
        return "risk_confirmation"
    if "выбери сложность" in t:
        return "difficulty"
    if "инстанс-данж запущен" in t:
        return "started"
    if "отчет инстанс-данжа" in t:
        return "report"
    # «Вы ещё в данже», «Вы уже находитесь в данже» и т.п. — по смыслу, а не по точной фразе
    if "в данже" in t and any(w in t for w in ("еще", "уже", "находишь", "находите", "идет")):
        return "already_in_dungeon"
    return "unknown"
