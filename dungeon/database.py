"""Общее JSON-хранилище каталога данжей, статистики добычи и истории прохождений."""

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_PATH = Path(__file__).resolve().parents[1] / "dungeon_data.json"


class DungeonDatabase:
    """Одно хранилище для всех аккаунтов процесса."""

    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.data = self._load()

    @staticmethod
    def _empty():
        return {"version": 1, "dungeons": {}, "history": []}

    def _load(self):
        if not self.path.exists():
            return self._empty()
        try:
            with self.path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Не удалось прочитать базу данжей: {self.path}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("dungeons"), dict):
            raise ValueError(f"Некорректная структура базы данжей: {self.path}")
        data.setdefault("version", 1)
        data.setdefault("history", [])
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

    def _get_dungeon(self, rank, name):
        rank = str(rank or "?").strip()
        name = str(name or "").strip()
        if not name:
            return None
        rank_group = self.data["dungeons"].setdefault(rank, {})
        return rank_group.setdefault(name, {
            "def": None,
            "runs": 0,
            "victories": 0,
            "defeats": 0,
            "empty_runs": 0,
            "loot_observations": 0,
            "loot": {},
        })

    def discover(self, entries):
        """Сохраняет все врата с радара, даже если в них не заходили."""
        changed = False
        for entry in entries:
            rank = str(entry.get("rank") or "?").strip()
            name = str(entry.get("name") or "").strip()
            if not name:
                continue
            is_new = name not in self.data["dungeons"].get(rank, {})
            dungeon = self._get_dungeon(rank, name)
            dungeon_def = entry.get("def")
            if dungeon_def is not None and dungeon["def"] != dungeon_def:
                dungeon["def"] = dungeon_def
                changed = True
            changed = changed or is_new
        if changed:
            self._save()

    def record_report(self, info, account, message_id):
        """Добавляет одно завершённое прохождение; повторная правка того же сообщения игнорируется."""
        name, rank = info.get("dungeon_name"), info.get("rank")
        if not name or not rank:
            return False

        if message_id is not None and any(
            run.get("account") == account and run.get("message_id") == message_id
            for run in self.data["history"]
        ):
            return False

        dungeon = self._get_dungeon(rank, name)
        dungeon["runs"] += 1
        result = info.get("result", "?")
        if result == "ПОБЕДА":
            dungeon["victories"] += 1
        elif result == "ПОРАЖЕНИЕ":
            dungeon["defeats"] += 1

        loot = info.get("loot") or {}
        empty = bool(info.get("empty_loot")) and not loot
        if loot or empty:
            dungeon["loot_observations"] += 1
        if empty:
            dungeon["empty_runs"] += 1

        for item, quantity in loot.items():
            if not item or quantity <= 0:
                continue
            stats = dungeon["loot"].setdefault(item, {
                "drops": 0,
                "quantity_total": 0,
                "quantity_min": quantity,
                "quantity_max": quantity,
            })
            stats["drops"] += 1
            stats["quantity_total"] += quantity
            stats["quantity_min"] = min(stats["quantity_min"], quantity)
            stats["quantity_max"] = max(stats["quantity_max"], quantity)

        self.data["history"].append({
            "account": account,
            "message_id": message_id,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "rank": str(rank),
            "dungeon": name,
            "result": result,
            "empty_loot": empty,
            "loot": loot,
        })
        self._save()
        return True
