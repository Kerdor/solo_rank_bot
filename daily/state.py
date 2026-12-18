"""Постоянная отметка о выполнении ежедневок по аккаунтам (дата UTC)."""

import json
from datetime import datetime, timezone
from pathlib import Path

STATE_FILE = Path(__file__).resolve().parent.parent / "daily_state.json"


def utc_today() -> str:
    """Текущая календарная дата UTC в формате YYYY-MM-DD."""
    return datetime.now(timezone.utc).date().isoformat()


def _load() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError):
        # Повреждённое/недоступное состояние не должно блокировать ежедневки.
        return {}
    return data if isinstance(data, dict) else {}


def is_completed_today(account: str) -> bool:
    """Были ли ежедневки аккаунта успешно завершены сегодня по UTC."""
    return _load().get(account) == utc_today()


def mark_completed(account: str) -> None:
    """Сохранить дату успешного завершения; запись атомарная."""
    data = _load()
    data[account] = utc_today()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(STATE_FILE)
