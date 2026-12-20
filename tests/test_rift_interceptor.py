from telegram.rift import _is_rift_message


def test_detects_full_unstable_rift_announcement():
    text = (
        "НЕСТАБИЛЬНЫЙ РАЗЛОМ\\n"
        "Пространство раскололось и внутри разлома проявилось нестабильное ядро маны.\\n\\n"
        "У охотников есть 7 минут, чтобы зафиксировать его сигнатуру.\\n"
        "Только просканировавшие ядро смогут участвовать в перехвате."
    )
    assert _is_rift_message(text)


def test_ignores_messages_with_only_rift_marker():
    assert not _is_rift_message("НЕСТАБИЛЬНЫЙ РАЗЛОМ")
    assert not _is_rift_message("Кто-нибудь видел нестабильный разлом?")


def test_ignores_unrelated_group_messages():
    assert not _is_rift_message("Появился обычный разлом")
    assert not _is_rift_message("Отчет инстанс-данжа")
