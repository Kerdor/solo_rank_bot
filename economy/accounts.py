"""Настройки персонажей для внутригровых передач ресурсов."""

PRIMARY_ACCOUNT = "kerdor"
TRADE_USERNAMES = {
    "kerdor": "@kerd0r",
    "anya": "@ang3sg1rl",
    "lex": "@goodxuwa",
}


def trade_username(account: str) -> str:
    """Возвращает Telegram-тег игрового персонажа для команды /trade."""
    try:
        return TRADE_USERNAMES[account]
    except KeyError as exc:
        raise ValueError(f"Для аккаунта {account!r} не задан Telegram-тег для /trade") from exc


def validate_trade_accounts(account_names: list[str]) -> None:
    """Проверяет, что основа и все подключённые аккаунты имеют настройки торговли."""
    missing = sorted(set(account_names) - TRADE_USERNAMES.keys())
    if missing:
        raise ValueError("Не заданы Telegram-теги для аккаунтов: " + ", ".join(missing))
    if PRIMARY_ACCOUNT not in account_names:
        raise ValueError(f"Основной аккаунт {PRIMARY_ACCOUNT!r} не подключён в .env")
