from telegram.chat import _is_trade_notification


def test_trade_completion_notice_is_not_a_dungeon_message():
    assert _is_trade_notification("Trade завершён. ID: 857b0c6e-b762-4105-b843-6660bfe3e8d8.")
    assert _is_trade_notification("Trade completed")


def test_regular_game_messages_are_not_trade_notifications():
    assert not _is_trade_notification("Отчет инстанс-данжа")
    assert not _is_trade_notification("Радар врат активирован")
