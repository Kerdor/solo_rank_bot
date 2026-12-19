"""Сборка GameState из уже полученного сообщения профиля."""

from datetime import datetime, timezone

from game_state.models import GameState
from parsers.profile import parse_energy, parse_hp, parse_power


def build_game_state(
    account: str,
    profile_text: str,
    *,
    observed_at: datetime | None = None,
    source_message_id: int | None = None,
) -> GameState:
    """Создаёт частичный снимок профиля.

    На первом этапе используем только поля, для которых в проекте уже есть
    проверенные парсеры. Остальные остаются None до изучения реального формата.
    """
    if not account or not account.strip():
        raise ValueError("Не указан аккаунт")

    text = profile_text or ""
    hp = parse_hp(text)
    energy = parse_energy(text)

    return GameState(
        account=account.strip(),
        observed_at=observed_at or datetime.now(timezone.utc),
        source_message_id=source_message_id,
        power=parse_power(text),
        vitals=__import__("game_state.models", fromlist=["Vitals"]).Vitals(
            hp_current=hp[0] if hp else None,
            hp_max=hp[1] if hp else None,
            energy_current=energy[0] if energy else None,
            energy_max=energy[1] if energy else None,
        ),
    )
