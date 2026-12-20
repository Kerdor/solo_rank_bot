from telegram.rift import _is_rift_message


def test_detects_unstable_rift_announcement():
    assert _is_rift_message("НЕСТАБИЛЬНЫЙ РАЗЛОМ\nПространство раскололось...")


def test_ignores_unrelated_group_messages():
    assert not _is_rift_message("Появился обычный разлом")
    assert not _is_rift_message("Отчет инстанс-данжа")
