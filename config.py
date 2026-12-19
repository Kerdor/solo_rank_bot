"""
Настройки селф-бота Solo Rank (несколько аккаунтов).

Ключи, телефоны и аккаунты читаются из файла .env рядом с этим файлом (см. .env.example).
Сам .env не публикуй и не коммить.
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _load_accounts() -> list:
    """Аккаунты n = 1, 2, 3...: SESSION_NAME_n (обязателен), PHONE_n, WAIT_FOR_ENERGY_n.

    WAIT_FOR_ENERGY_n=true  → ждать энергию (истощение выключено);
    WAIT_FOR_ENERGY_n=false → входить в истощении. Закомментированные в .env аккаунты пропускаются.
    """
    accounts = []
    for n in range(1, 21):
        session = os.getenv(f"SESSION_NAME_{n}", "").strip()
        if not session:
            continue
        accounts.append({
            "name": Path(session).name,
            "phone": os.getenv(f"PHONE_{n}", "").strip(),
            "session": session,
            "allow_exhausted": not _env_bool(f"WAIT_FOR_ENERGY_{n}", True),
        })
    return accounts


# ============================== НАСТРОЙКИ ==============================

API_ID = int(os.getenv("API_ID", "0") or 0)
API_HASH = os.getenv("API_HASH", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "solo_rank_bot").strip().lstrip("@")

# На ходу режим истощения переключается командой /exhaust on|off в «Избранном» аккаунта.
ACCOUNTS = _load_accounts()

# ---- поведение ----
RUN_DAILY_ON_START = True     # один раз пройти /daily при запуске
HP_RESUME_PERCENT = 50        # после низкого HP ждём, пока в профиле станет не меньше этого %
HP_CHECK_INTERVAL = 120       # сек между проверками HP в профиле
ENERGY_CHECK_INTERVAL = 300   # сек между проверками энергии в профиле
ENTER_WEAKEST_IF_NONE_SAFE = True   # нет безопасных врат → идти в самые слабые (False — ждать)
NO_GATES_WAIT = 600           # сек ждать, если безопасных врат нет, а ENTER_WEAKEST_IF_NONE_SAFE = False
STALE_DUNGEON_WAIT = 600      # сек ждать отчёт, если бот сказал «уже находишься в данже»

RESPONSE_TIMEOUT = 40         # сек ждать ответ игры на команду / нажатие
REPORT_EXTRA_WAIT = 90        # запас к времени данжа при ожидании отчёта
DEFAULT_DUNGEON_ETA_MINUTES = 3
RETRY_DELAY = 60              # пауза после неудачного захода

# --- ограничение скорости (против FloodWait и временных ограничений Telegram) ---
ACTION_GAP = (8.0, 12.0)      # пауза между любыми двумя действиями аккаунта (команда / клик), сек
MAX_ACTIONS_PER_MINUTE = 6   # потолок действий в минуту на один аккаунт
FLOOD_SLOW_MINUTES = 30       # после FloodWait паузы ×2, потолок вдвое ниже — на столько минут
COMMAND_DELAY = 5.0           # пауза после «Слишком много команд» от игры (растёт с каждой попыткой)
START_STAGGER = (20, 90)      # сдвиг старта аккаунтов друг от друга, сек (умножается на номер)

# =======================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("solo_rank_bot")
