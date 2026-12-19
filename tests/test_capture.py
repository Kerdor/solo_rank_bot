import json

from telegram.capture import MessageCapture, serialize_message


class FakeRawButton:
    data = b"callback\\x00data"
    url = None


class FakeButton:
    text = "Войти"
    button = FakeRawButton()


class FakeMessage:
    id = 42
    raw_text = "Выберите врата"
    date = None
    peer_id = None
    buttons = [[FakeButton()]]


def test_serialize_message_keeps_button_text_and_callback_data():
    result = serialize_message(FakeMessage(), "test", "new")
    button = result["button_rows"][0][0]
    assert result["text"] == "Выберите врата"
    assert button["text"] == "Войти"
    assert button["data"]["hex"] == b"callback\\x00data".hex()


def test_capture_appends_jsonl(tmp_path):
    capture = MessageCapture("account", tmp_path)
    capture.record(FakeMessage(), "new")
    capture.record(FakeMessage(), "edited")
    lines = capture.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["event"] == "new"
    assert json.loads(lines[1])["event"] == "edited"
