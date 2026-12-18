"""Самообучение ежедневок: запоминаем верные и неверные кнопки по сценам (daily_knowledge.json)."""

import json
import random
from pathlib import Path

from parsers.text import norm

KNOWLEDGE_FILE = Path(__file__).resolve().parent.parent / "daily_knowledge.json"
SERVICE_WORDS = ("обновить", "к ежедневным заданиям", "следующее испытание")
AVOID_WORDS = ("зель",)        # зелья без нужды не пробуем (только если больше не из чего выбирать)


def answer_options(texts) -> list:
    """Кнопки-ответы сцены: без служебных («Обновить», «К ежедневным заданиям» и т.п.)."""
    return [t for t in texts if not any(w in norm(t) for w in SERVICE_WORDS)]


def scene_key(text: str):
    """Ключ сцены: название испытания + последний абзац (там сама сцена, счётчики не входят)."""
    paras = [p.strip() for p in text.replace("\r\n", "\n").strip().split("\n\n") if p.strip()]
    if not paras:
        return None
    trial = norm(paras[0].splitlines()[0]).split("·")[0].strip()
    return f"{trial}|{' '.join(norm(paras[-1]).split())}"


def _find(options, text):
    t = norm(text)
    return next((o for o in options if norm(o) == t), None)


class Knowledge:
    def __init__(self, path=KNOWLEDGE_FILE):
        self.path = Path(path)
        self.data = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.data = {}

    def save(self):
        try:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def choose(self, key, options, manual=None):
        """(кнопка, причина). Порядок: выученное верное → готовое правило → проба среди ещё не неверных."""
        entry = self.data.get(key) or {}
        wrong = entry.get("wrong", [])
        if entry.get("correct") in options:
            return entry["correct"], "выучено"
        rule = _find(options, manual) if manual else None
        if rule and rule not in wrong:            # если правило оказалось неверным, оно больше не берётся
            return rule, "правило"
        left = [o for o in options if o not in wrong]
        pool = [o for o in left if not any(w in norm(o) for w in AVOID_WORDS)] or left
        if pool:
            return random.choice(pool), "проба"
        self.data.pop(key, None)                  # все варианты «неверные» — игра, видимо, изменилась
        self.save()
        return random.choice(options), "проба"

    def record(self, key, answer, correct: bool):
        entry = self.data.setdefault(key, {"correct": None, "wrong": []})
        if correct:
            entry["correct"] = answer
            if answer in entry["wrong"]:
                entry["wrong"].remove(answer)
        else:
            if answer not in entry["wrong"]:
                entry["wrong"].append(answer)
            if entry.get("correct") == answer:
                entry["correct"] = None
        self.save()


KNOWLEDGE = Knowledge()