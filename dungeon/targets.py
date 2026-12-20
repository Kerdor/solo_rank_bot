"""Персональные маршруты данжей для каждого аккаунта."""

import json
import os
import tempfile
from pathlib import Path


DEFAULT_PATH = Path(__file__).resolve().parents[1] / "dungeon_targets.json"


def _key(value):
    return " ".join(str(value or "").casefold().split())


class DungeonTargets:
    """Хранит приоритетный список данжей и режим выбора отдельно для каждого аккаунта."""

    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.data = self._load()

    @staticmethod
    def _empty():
        return {"version": 1, "accounts": {}}

    def _load(self):
        if not self.path.exists():
            return self._empty()
        try:
            with self.path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Не удалось прочитать маршруты данжей: {self.path}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("accounts"), dict):
            raise ValueError(f"Некорректная структура маршрутов данжей: {self.path}")
        data.setdefault("version", 1)
        return data

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(
            prefix=f"{self.path.name}.", suffix=".tmp", dir=self.path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(self.data, file, ensure_ascii=False, indent=2)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp_path, self.path)
        except Exception:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass
            raise

    def get(self, account):
        config = self.data["accounts"].get(account, {})
        return {
            "mode": config.get("mode", "strict"),
            "targets": [dict(item) for item in config.get("targets", [])],
        }

    def add(self, account, rank, name):
        rank = str(rank or "*").strip().upper()
        name = str(name or "").strip()
        if not name:
            raise ValueError("Название данжа не может быть пустым.")
        if not rank:
            rank = "*"
        config = self.data["accounts"].setdefault(
            account, {"mode": "strict", "targets": []}
        )
        config.setdefault("mode", "strict")
        config.setdefault("targets", [])
        if any(
            _key(item.get("name")) == _key(name)
            and str(item.get("rank", "*")).upper() == rank
            for item in config["targets"]
        ):
            return False
        config["targets"].append({"rank": rank, "name": name})
        self._save()
        return True

    def remove(self, account, index):
        config = self.data["accounts"].get(account)
        if not config or not 1 <= index <= len(config.get("targets", [])):
            return None
        removed = config["targets"].pop(index - 1)
        self._save()
        return removed

    def clear(self, account):
        config = self.data["accounts"].setdefault(
            account, {"mode": "strict", "targets": []}
        )
        count = len(config.get("targets", []))
        config["targets"] = []
        self._save()
        return count

    def set_mode(self, account, mode):
        if mode not in ("strict", "flex"):
            raise ValueError("Режим должен быть strict или flex.")
        config = self.data["accounts"].setdefault(
            account, {"mode": mode, "targets": []}
        )
        config["mode"] = mode
        config.setdefault("targets", [])
        self._save()

    def choose(self, account, entries, power):
        """Возвращает первый безопасный данж из маршрута; None, если подходящего нет."""
        config = self.get(account)
        for target in config["targets"]:
            target_name = _key(target.get("name"))
            target_rank = str(target.get("rank", "*")).upper()
            for entry in entries:
                if _key(entry.get("name")) != target_name:
                    continue
                if target_rank != "*" and str(entry.get("rank") or "?").upper() != target_rank:
                    continue
                dungeon_def = entry.get("def")
                if dungeon_def is not None and power is not None and dungeon_def < power:
                    return entry
        return None
