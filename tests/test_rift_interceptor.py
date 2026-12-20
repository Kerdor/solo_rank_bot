from types import SimpleNamespace

from telegram.rift import _find_only_button, _is_rift_message


def test_detects_full_unstable_rift_announcement():
    text = (
        "НЕСТАБИЛЬНЫЙ РАЗЛОМ\n"
        "Пространство раскололось и внутри разлома проявилось нестабильное ядро маны.\n\n"
        "У охотников есть 7 минут, чтобы зафиксировать его сигнатуру.\n"
        "Только просканировавшие ядро смогут участвовать в перехвате."
    )
    assert _is_rift_message(text)


def test_ignores_messages_with_only_rift_marker():
    assert not _is_rift_message("НЕСТАБИЛЬНЫЙ РАЗЛОМ")
    assert not _is_rift_message("Кто-нибудь видел нестабильный разлом?")


def test_ignores_unrelated_group_messages():
    assert not _is_rift_message("Появился обычный разлом")
    assert not _is_rift_message("Отчет инстанс-данжа")



def test_intercept_uses_only_button_even_if_its_label_is_unexpected():
    button = SimpleNamespace(text="⚡ Захватить")
    message = SimpleNamespace(buttons=[[button]])

    assert _find_only_button(message) is button


def test_intercept_does_not_guess_when_message_has_multiple_buttons():
    first = SimpleNamespace(text="Назад")
    second = SimpleNamespace(text="Продолжить")
    message = SimpleNamespace(buttons=[[first, second]])

    assert _find_only_button(message) is None


def test_intercept_does_not_click_when_message_has_no_buttons():
    message = SimpleNamespace(buttons=None)

    assert _find_only_button(message) is None
