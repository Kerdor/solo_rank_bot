from datetime import date

from daily import state


def test_completion_is_saved_per_account_and_survives_reload(tmp_path, monkeypatch):
    path = tmp_path / "daily_state.json"
    monkeypatch.setattr(state, "STATE_FILE", path)
    monkeypatch.setattr(state, "utc_today", lambda: "2026-12-19")

    assert not state.is_completed_today("account_a")
    state.mark_completed("account_a")

    assert state.is_completed_today("account_a")
    assert not state.is_completed_today("account_b")
    assert '"account_a": "2026-12-19"' in path.read_text(encoding="utf-8")


def test_completion_expires_at_utc_date_change(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_FILE", tmp_path / "daily_state.json")
    current = ["2026-12-19"]
    monkeypatch.setattr(state, "utc_today", lambda: current[0])

    state.mark_completed("account_a")
    assert state.is_completed_today("account_a")

    current[0] = "2026-12-20"
    assert not state.is_completed_today("account_a")


def test_corrupt_state_does_not_crash(tmp_path, monkeypatch):
    path = tmp_path / "daily_state.json"
    path.write_text("{broken", encoding="utf-8")
    monkeypatch.setattr(state, "STATE_FILE", path)
    monkeypatch.setattr(state, "utc_today", lambda: "2026-12-19")

    assert not state.is_completed_today("account_a")
