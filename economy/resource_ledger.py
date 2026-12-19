"""Общий учёт ресурсов команды и резервирование предметов под сделки."""

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_PATH = Path(__file__).resolve().parents[1] / "team_resources.json"

ACTIVE_STATUSES = {
    "queued", "preparing", "sent", "accepting",
}
TERMINAL_STATUSES = {"completed", "failed", "expired", "cancelled"}
ALLOWED_TRANSITIONS = {
    "queued": {"preparing", "cancelled"},
    "preparing": {"sent", "failed", "cancelled"},
    "sent": {"accepting", "completed", "failed", "expired", "cancelled"},
    "accepting": {"completed", "failed", "expired", "cancelled"},
}


def _now():
    return datetime.now(timezone.utc).isoformat()


class ResourceLedger:
    """JSON-реестр инвентарей и сделок всех персонажей одного процесса.

    Инвентари содержат последние наблюдения, а не предполагаемые остатки.
    Сделка резервирует предмет до подтверждённого завершения или отмены.
    """

    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.data = self._load()

    @staticmethod
    def _empty():
        return {"version": 1, "inventories": {}, "transfers": []}

    def _load(self):
        if not self.path.exists():
            return self._empty()
        try:
            with self.path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Не удалось прочитать реестр ресурсов: {self.path}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("inventories"), dict):
            raise ValueError(f"Некорректная структура реестра ресурсов: {self.path}")
        if not isinstance(data.get("transfers", []), list):
            raise ValueError(f"Некорректный список сделок: {self.path}")
        data.setdefault("version", 1)
        data.setdefault("transfers", [])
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

    def update_inventory(self, account, items, observed_at=None):
        """Сохраняет полный снимок инвентаря: {название предмета: количество}."""
        account = str(account).strip()
        if not account:
            raise ValueError("Не указан аккаунт")
        normalized = {}
        for item, quantity in items.items():
            item = str(item).strip()
            if not item:
                raise ValueError("Название предмета не может быть пустым")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
                raise ValueError(f"Некорректное количество предмета {item!r}")
            if quantity:
                normalized[item] = quantity
        previous = self.data["inventories"].get(account, {})
        self.data["inventories"][account] = {
            "items": normalized,
            "observed_at": observed_at or _now(),
            "revision": previous.get("revision", 0) + 1,
        }
        self._save()

    def inventory(self, account):
        record = self.data["inventories"].get(account)
        return dict(record["items"]) if record else {}

    def accounts(self):
        return sorted(self.data["inventories"])

    def _reserved(self, account, item):
        inventory = self.data["inventories"].get(account, {})
        revision = inventory.get("revision", 0)
        reserved = 0
        for transfer in self.data["transfers"]:
            if transfer["donor"] != account or transfer["item"] != item:
                continue
            if transfer["status"] in ACTIVE_STATUSES:
                reserved += transfer["quantity"]
            elif (
                transfer["status"] == "completed"
                and revision <= transfer.get("donor_revision_at_completion", revision)
            ):
                # Сделка завершена, но снимок инвентаря донора ещё старый.
                reserved += transfer["quantity"]
        return reserved

    def available(self, account, item):
        """Количество, не занятое активными сделками."""
        return max(0, self.inventory(account).get(item, 0) - self._reserved(account, item))

    def team_available(self, item):
        return sum(self.available(account, item) for account in self.accounts())

    def plan_transfer(self, donor, recipient, item, quantity):
        """Создаёт одну сделку: один предмет одного донора и одно количество."""
        donor, recipient, item = str(donor).strip(), str(recipient).strip(), str(item).strip()
        if not donor or not recipient or not item:
            raise ValueError("Донор, получатель и предмет обязательны")
        if donor == recipient:
            raise ValueError("Донор и получатель должны быть разными аккаунтами")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("Количество должно быть положительным целым числом")
        available = self.available(donor, item)
        if quantity > available:
            raise ValueError(
                f"Недостаточно свободного ресурса {item!r} у {donor}: "
                f"доступно {available}, запрошено {quantity}"
            )
        now = _now()
        transfer = {
            "id": uuid.uuid4().hex,
            "donor": donor,
            "recipient": recipient,
            "item": item,
            "quantity": quantity,
            "status": "queued",
            "created_at": now,
            "updated_at": now,
            "error": None,
        }
        self.data["transfers"].append(transfer)
        self._save()
        return dict(transfer)

    def plan_team_transfer(self, recipient, item, quantity, preferred_donor=None):
        """Распределяет потребность между донорами; каждая запись — отдельная сделка.

        Если суммарного свободного остатка не хватает, ничего не резервируется.
        """
        recipient, item = str(recipient).strip(), str(item).strip()
        if not recipient or not item:
            raise ValueError("Получатель и предмет обязательны")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("Количество должно быть положительным целым числом")

        donors = [account for account in self.accounts() if account != recipient]
        donors.sort(key=lambda account: (-self.available(account, item), account))
        if preferred_donor in donors:
            donors.remove(preferred_donor)
            donors.insert(0, preferred_donor)

        remaining = quantity
        allocations = []
        for donor in donors:
            amount = min(remaining, self.available(donor, item))
            if amount:
                allocations.append((donor, amount))
                remaining -= amount
            if remaining == 0:
                break
        if remaining:
            raise ValueError(
                f"Команде не хватает {remaining} шт. {item!r}; "
                f"свободно всего {quantity - remaining}"
            )

        # Все проверки выполнены до первой записи: частичного резервирования не будет.
        created = []
        now = _now()
        for donor, amount in allocations:
            transfer = {
                "id": uuid.uuid4().hex,
                "donor": donor,
                "recipient": recipient,
                "item": item,
                "quantity": amount,
                "status": "queued",
                "created_at": now,
                "updated_at": now,
                "error": None,
            }
            self.data["transfers"].append(transfer)
            created.append(dict(transfer))
        self._save()
        return created

    def set_status(self, transfer_id, status, error=None):
        """Меняет статус только по разрешённому переходу."""
        transfer = self.get_transfer(transfer_id)
        if transfer is None:
            raise KeyError(f"Сделка {transfer_id!r} не найдена")
        current = transfer["status"]
        if status not in ALLOWED_TRANSITIONS.get(current, set()):
            raise ValueError(f"Недопустимый переход сделки: {current} -> {status}")
        transfer["status"] = status
        transfer["updated_at"] = _now()
        transfer["error"] = error
        if status == "completed":
            inventory = self.data["inventories"].get(transfer["donor"], {})
            transfer["donor_revision_at_completion"] = inventory.get("revision", 0)
        self._save()
        return dict(transfer)

    def get_transfer(self, transfer_id):
        for transfer in self.data["transfers"]:
            if transfer["id"] == transfer_id:
                return transfer
        return None

    def list_transfers(self, statuses=None):
        transfers = self.data["transfers"]
        if statuses is not None:
            statuses = set(statuses)
            transfers = [t for t in transfers if t["status"] in statuses]
        return [dict(transfer) for transfer in transfers]

    def queue_next(self, donor=None):
        """Возвращает и атомарно переводит первую подходящую сделку в preparing."""
        for transfer in self.data["transfers"]:
            if transfer["status"] == "queued" and (
                donor is None or transfer["donor"] == donor
            ):
                return self.set_status(transfer["id"], "preparing")
        return None
