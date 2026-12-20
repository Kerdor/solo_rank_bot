from types import SimpleNamespace

from dungeon.recovery import _duration_seconds, _is_recovery_completed


def test_duration_seconds_supports_compact_and_full_russian_units():
    assert _duration_seconds("3м 52с") == 232
    assert _duration_seconds("10 минут") == 600
    assert _duration_seconds("1 ч 5 мин") == 3900
    assert _duration_seconds("2 часа 10 минут 5 секунд") == 7805


def test_duration_seconds_returns_none_without_duration():
    assert _duration_seconds("Сеанс активен") is None


def test_recognizes_hot_springs_completion_messages():
    for text in (
        "Восстановление завершено",
        "Сеанс завершен",
        "Сеанс завершён",
        "Лечение завершено",
    ):
        assert _is_recovery_completed(SimpleNamespace(raw_text=text))


def test_ignores_unrelated_messages():
    assert not _is_recovery_completed(SimpleNamespace(raw_text="Сеанс активен"))
