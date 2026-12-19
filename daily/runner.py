"""Прохождение /daily с самообучением.

Меню → испытание → сцены → результат. Ответ выбирается только по накопленной базе JSON
или пробуется среди ещё не проверенных вариантов. Результат определяется по счётчику
«Верно: N · ошибок: M» в следующем сообщении.
"""

import datetime
import re
from pathlib import Path

from config import RESPONSE_TIMEOUT
from daily.knowledge import KNOWLEDGE, answer_options, scene_key
from parsers.text import norm
from telegram.buttons import button_texts, find_button

UNKNOWN_FILE = Path(__file__).resolve().parent.parent / "unknown_scenes.txt"

DONE_RE = re.compile(r"Ежедневная тренировка:\s*3/3")
MENU_LINE_RE = re.compile(r"^\s*(\d+)\.\s+(.+?)\s+·\s+.+?\s+·\s+(.+?)\s*$", re.M)
SCORE_RE = re.compile(r"Верно:\s*(\d+)\s*·\s*ошибок:\s*(\d+)")
STEP_RE = re.compile(r"шаг\s+(\d+)/(\d+)")
SEQUENCE_RE = re.compile(r"Запомни порядок:\s*(.+)", re.I)

DONE_WORDS = ("пройден", "выполнен", "заверш", "готов")
NOT_DONE_WORDS = ("не пройд", "не выполн", "не засчитан", "провал")
RETRY_WORDS = ("повтор", "заново", "еще раз", "снова")

MAX_MESSAGES = 150          # предохранитель от бесконечного цикла
MAX_FAILED_TRIALS = 8       # сколько провалов за запуск терпим


def menu_next_pending(text: str):
    """Меню /daily → текст кнопки первого непройденного испытания ('1. Опасный проход') или None."""
    for n, title, status in MENU_LINE_RE.findall(text):
        s = norm(status)
        done = any(w in s for w in DONE_WORDS) and not any(w in s for w in NOT_DONE_WORDS)
        if not done:
            return f"{n}. {title}"
    return None


def _is_failure(text: str) -> bool:
    n = norm(text)
    if any(w in n for w in NOT_DONE_WORDS):
        return True
    score, step = SCORE_RE.search(text), STEP_RE.search(n)
    return bool(score and step and int(score[2]) * 2 >= int(step[2]))   # ≥50% ошибок


def _sequence_key(value: str) -> tuple[str, ...]:
    """Нормализует последовательность, не завися от вида стрелок и пробелов."""
    parts = re.split(r"\s*(?:→|->|➜|⟶)\s*", value or "")
    return tuple(re.sub(r"[^a-zа-я0-9]", "", norm(part)) for part in parts if part.strip())


def _judge(chat, pending, text: str):
    """Оцениваем прошлый ответ по счётчикам в новом сообщении и запоминаем."""
    if pending is None:
        return
    key, answer, ok0, bad0 = pending
    m = SCORE_RE.search(text)
    if not m:
        return
    ok, bad = int(m[1]), int(m[2])
    if bad > bad0:
        KNOWLEDGE.record(key, answer, False)
        chat.log.info("daily: %r — неверно, запомнил", answer)
    elif ok > ok0:
        KNOWLEDGE.record(key, answer, True)
        chat.log.info("daily: %r — верно, запомнил", answer)


async def _loaded(chat, msg):
    """Сообщение с подгруженными кнопками (если их нет — перечитываем один раз)."""
    if button_texts(msg) or not hasattr(chat, "client"):
        return msg
    try:
        fresh = await chat.client.get_messages(chat.bot, ids=msg.id)
        return fresh or msg
    except Exception:
        return msg


def _first_button(msg, names):
    return next((n for n in names if find_button(msg, n)), None)


async def _record_unknown(chat, msg) -> None:
    """Дописывает сцену (текст + кнопки) в unknown_scenes.txt, повторы пропускает."""
    text = (msg.raw_text or "").strip()
    old = UNKNOWN_FILE.read_text(encoding="utf-8") if UNKNOWN_FILE.exists() else ""
    if text in old:
        return
    buttons = [b for b in button_texts(msg) if "Обновить" not in b and "К ежедневным" not in b]
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with UNKNOWN_FILE.open("a", encoding="utf-8") as f:
        f.write(f"=== {stamp}\n{text}\nКНОПКИ: {' | '.join(buttons)}\nОТВЕТ: \n\n")
    chat.log.info("daily: сцена записана в %s", UNKNOWN_FILE.name)


async def run_daily(chat) -> bool:
    chat.log.info("daily: старт")
    await chat.send("/daily")
    last, pending, failed = None, None, 0
    remembered_sequence = None

    for _ in range(MAX_MESSAGES):
        msg = await chat.wait(timeout=RESPONSE_TIMEOUT)
        if msg is None:
            chat.log.warning("daily: нет ответа")
            return False
        text = msg.raw_text or ""
        if text == last:                      # повторная правка без изменений
            continue
        last = text
        n = norm(text)
        msg = await _loaded(chat, msg)
        _judge(chat, pending, text)
        pending = None

        # ---- задания на запоминание последовательности ----
        if "запомните последовательность" in n and "запомни порядок" in n:
            match = SEQUENCE_RE.search(text)
            if not match:
                chat.log.error("daily: не удалось прочитать запоминаемую последовательность:\n%s", text)
                await _record_unknown(chat, msg)
                return False
            remembered_sequence = match.group(1).strip()
            if not _first_button(msg, ("Я запомнил",)):
                chat.log.error("daily: нет кнопки подтверждения запоминания")
                await _record_unknown(chat, msg)
                return False
            chat.log.info("daily: запомнил последовательность: %s", remembered_sequence)
            if not await chat.click(msg, "Я запомнил"):
                return False
            continue

        if "исходная последовательность скрыта" in n:
            options = answer_options(button_texts(msg))
            expected = _sequence_key(remembered_sequence) if remembered_sequence else ()
            answer = next((option for option in options
                           if expected and _sequence_key(option) == expected), None)
            if answer is None:
                chat.log.error("daily: не нашёл сохранённую последовательность среди вариантов:\n%s", text)
                await _record_unknown(chat, msg)
                return False
            key = scene_key(text)
            score = SCORE_RE.search(text)
            pending = (key, answer, int(score[1]), int(score[2])) if score else None
            chat.log.info("daily: восстановил последовательность: %s", answer)
            if not await chat.click(msg, answer):
                return False
            remembered_sequence = None
            continue

        # ---- меню ежедневных испытаний ----
        if "твой прогресс" in n:
            if re.search(r"прогресс:\s*3/3", n):
                chat.log.info("daily: 3/3 в меню, готово")
                return True
            target = menu_next_pending(text)
            if target is None:
                chat.log.error("daily: в меню нет непройденных испытаний:\n%s", text)
                return False
            chat.log.info("daily: открываю «%s»", target)
            if not await chat.click(msg, target):
                return False
            continue

        # ---- экран результата ----
        if n.lstrip().startswith("[система]"):
            if DONE_RE.search(text):
                chat.log.info("daily: 3/3, готово")
                return True
            if _is_failure(text):
                failed += 1
                chat.log.warning("daily: испытание не пройдено (%s из %s) — повторяю с учётом выученного",
                                 failed, MAX_FAILED_TRIALS)
                if failed > MAX_FAILED_TRIALS:
                    return False
                names = RETRY_WORDS + ("К ежедневным заданиям",)
            else:
                names = ("Следующее испытание", "К ежедневным заданиям")
            target = _first_button(msg, names)
            if target is None:
                chat.log.error("daily: на экране результата нет нужной кнопки:\n%s", text)
                await _record_unknown(chat, msg)
                return False
            if not await chat.click(msg, target):
                return False
            continue

        # ---- сцена ----
        if STEP_RE.search(n):
            key = scene_key(text)
            options = answer_options(button_texts(msg))
            if options:
                answer, why = KNOWLEDGE.choose(key, options)
            else:
                answer, why = None, "нет вариантов"
            if answer is None:
                chat.log.error("daily: не из чего выбирать:\n%s", text)
                await _record_unknown(chat, msg)
                return False
            chat.log.info("daily: %s (%s)", answer, why)
            score = SCORE_RE.search(text)
            pending = (key, answer, int(score[1]), int(score[2])) if score else None
            if not await chat.click(msg, answer):
                return False
            continue

        chat.log.error("daily: незнакомый экран, останавливаюсь:\n%s", text)
        await _record_unknown(chat, msg)
        return False
    return False