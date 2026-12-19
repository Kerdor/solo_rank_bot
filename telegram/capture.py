"""Автоматическая запись сообщений игры и их кнопок для последующего анализа."""

import base64
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def _button_data(button):
    raw = getattr(button, "button", button)
    data = getattr(raw, "data", None)
    if data is None:
        return None
    if isinstance(data, bytes):
        return {"hex": data.hex(), "base64": base64.b64encode(data).decode("ascii")}
    return str(data)


def serialize_message(msg, account: str, event_type: str) -> dict:
    """Преобразует сообщение Telethon в JSON-совместимую запись."""
    rows = []
    for row in (getattr(msg, "buttons", None) or []):
        serialized_row = []
        for button in row:
            raw = getattr(button, "button", button)
            serialized_row.append({
                "text": getattr(button, "text", None) or getattr(raw, "text", None),
                "type": type(raw).__name__,
                "data": _button_data(button),
                "url": getattr(raw, "url", None),
            })
        rows.append(serialized_row)

    date = getattr(msg, "date", None)
    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        "account": account,
        "chat_id": getattr(getattr(msg, "peer_id", None), "user_id", None)
                   or getattr(getattr(msg, "peer_id", None), "channel_id", None)
                   or getattr(getattr(msg, "peer_id", None), "chat_id", None),
        "message_id": getattr(msg, "id", None),
        "message_date": date.isoformat() if date else None,
        "text": getattr(msg, "raw_text", None) or "",
        "button_rows": rows,
    }


class MessageCapture:
    """Добавляет сообщения в отдельный JSONL-файл для каждого аккаунта."""

    def __init__(self, account: str, directory="debug_capture"):
        safe_name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", account).strip("._") or "account"
        self.path = Path(directory) / f"{safe_name}.jsonl"

    def record(self, msg, event_type: str) -> None:
        entry = serialize_message(msg, self.path.stem, event_type)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\\n")
