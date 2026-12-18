"""Прохождение /daily с самообучением.

Меню → испытание → сцены → результат. Кнопку выбираем по выученному, по готовым правилам
(trials.py) или пробуем ещё не проверенные. Верно или нет — по счётчику «Верно: N · ошибок: M»
в следующем сообщении. Провал (≥50% ошибок) → назад в меню и заново, уже с учётом выученного.
"""

import datetime
import re
from pathlib import Path

from config import RESPONSE_TIMEOUT
from daily.knowledge import KNOWLEDGE, answer_options, scene_key
from daily.trials import pick_answer
from parsers.text import norm
from telegram.buttons import button_texts, find_button

UNKNOWN_FILE = Path(__file__).resolve().parent.parent / "unknown_scenes.txt"

DONE_RE = re.compile(r"Ежедневная тренировка:\s*3/3")
MENU_LINE_RE = re.compile(r"^\s*(\d+)\.\s+(.+?)\s+·\s+.+?\s+·\s+(.+?)\s*$", re.M)
SCORE_RE = re.compile(r"Верно:\s*(\d+)\s*·\s*ошибок:\s*(\d+)")
STEP_RE = re.compile(r"шаг\s+(\d+)/(\d+)")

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
            manual = pick_answer(text)
            if options:
                answer, why = KNOWLEDGE.choose(key, options, manual)
            else:
                answer, why = manual, "правило"
            if answer is None:
                chat.log.error("daily: не из чего выбирать:\n%s", text)
                await _record_unknown(chat, msg)
                return False
            if why == "проба":
                await _record_unknown(chat, msg)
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