import asyncio

import pytest

from dungeon.cycle import run_cycle
from dungeon.database import DungeonDatabase
from parsers.messages import classify
from telegram.buttons import find_button
from tests import samples as s
from tests.fakes import FakeChat, Msg


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    async def fake_sleep(*a, **k):
        return None
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)


def radar():
    return Msg(s.RADAR, s.RADAR_BUTTONS)


def difficulty():
    return Msg(s.DIFFICULTY, s.DIFFICULTY_BUTTONS)


def test_normal_run():
    chat = FakeChat(
        on_send={"/dungeon": [radar()]},
        on_click={"Войти #1": [difficulty()],
                  "Обычная": [[Msg(s.STARTED), Msg(s.REPORT)]]})
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == ["Войти #1", "Обычная"]
    assert chat.sent == ["/dungeon"]


def test_stale_radar_edit_is_ignored_after_gate_click():
    initial_radar = radar()
    chat = FakeChat(
        on_send={"/dungeon": [initial_radar]},
        on_click={"Войти #1": [[
            Msg(s.RADAR, s.RADAR_BUTTONS, message_id=initial_radar.id),
            Msg(s.STARTED),
            Msg(s.REPORT),
        ]]},
    )
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == ["Войти #1"]


def test_edited_message_can_become_risk_confirmation_after_gate_click():
    initial_radar = radar()
    chat = FakeChat(
        on_send={"/dungeon": [initial_radar]},
        on_click={
            "Войти #1": [Msg(s.RISK_CONFIRMATION, s.RISK_CONFIRMATION_BUTTONS,
                             message_id=initial_radar.id)],
            "Войти с риском": [[Msg(s.STARTED), Msg(s.REPORT)]],
        },
    )
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == ["Войти #1", "Войти с риском"]


def test_risk_confirmation_is_recognized():
    assert classify(s.RISK_CONFIRMATION) == "risk_confirmation"


def test_risk_confirmation_clicks_button_ignoring_emoji():
    chat = FakeChat(
        on_send={"/dungeon": [radar()]},
        on_click={
            "Войти #1": [Msg(s.RISK_CONFIRMATION, s.RISK_CONFIRMATION_BUTTONS)],
            "Войти с риском": [[Msg(s.STARTED), Msg(s.REPORT)]],
        })
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == ["Войти #1", "Войти с риском"]


def test_button_matching_ignores_emoji_inside_words():
    msg = Msg("подтверждение", ["⚔️ Войти 🔥 с 😈 риском", "❌ Отмена"])
    button = find_button(msg, "Войти с риском")
    assert button is not None
    assert button.text == "⚔️ Войти 🔥 с 😈 риском"


def test_low_hp_never_enters():
    chat = FakeChat(on_send={
        "/dungeon": [Msg(s.LOW_HP, ["✅ Войти с риском", "❌ Отмена"])],
        "/heal": [Msg("Лечебный предмет не найден в инвентаре.")],
        "/profile": [Msg(s.profile(803, 2650, 100, 184)), Msg(s.profile(2650, 2650, 100, 184))]})
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == []
    assert chat.sent == ["/dungeon", "/heal", "/profile", "/profile"]


def test_low_hp_and_energy_together_is_hp_first():
    chat = FakeChat(on_send={
        "/dungeon": [Msg("⚠️ Недостаточно энергии и низкое HP.\n\nВы собираетесь войти...", ["Отмена"])],
        "/heal": [Msg("HP восстановлено: 263. HP: 2830.")],
        "/profile": [Msg(s.profile(2830, 2830, 5, 184))]})
    assert asyncio.run(run_cycle(chat)) is True
    assert "/energy" not in chat.sent and chat.clicked == []


def test_energy_restored_restarts():
    chat = FakeChat(on_send={
        "/dungeon": [Msg(s.LOW_ENERGY, s.LOW_ENERGY_BUTTONS)],
        "/energy": [Msg("⚡ Энергия восстановлена: +34\nБаланс: 184/184 EN")]})
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == [] and chat.sent == ["/dungeon", "/energy"]


def test_low_energy_exhaustion_on():
    chat = FakeChat(
        allow_exhausted=True,
        on_send={"/dungeon": [radar()], "/energy": [Msg("Энергия уже полная.")]},
        on_click={"Войти #1": [difficulty()],
                  "Обычная": [Msg(s.LOW_ENERGY, s.LOW_ENERGY_BUTTONS)],
                  "Войти в истощении": [[Msg(s.STARTED), Msg(s.REPORT)]]})
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == ["Войти #1", "Обычная", "Войти в истощении"]


def test_low_energy_exhaustion_off_waits():
    chat = FakeChat(
        allow_exhausted=False,
        on_send={"/dungeon": [radar()], "/energy": [Msg("Энергия уже полная.")],
                 "/profile": [Msg(s.profile(2830, 2830, 10, 184)), Msg(s.profile(2830, 2830, 184, 184))]},
        on_click={"Войти #1": [difficulty()],
                  "Обычная": [Msg(s.LOW_ENERGY, s.LOW_ENERGY_BUTTONS)]})
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == ["Войти #1", "Обычная"]
    assert chat.sent.count("/profile") == 2


def test_no_safe_gates_enters_weakest_when_fallback_enabled():
    weak = s.RADAR.replace("Эффективная мощность: 836", "Эффективная мощность: 300")
    chat = FakeChat(
        on_send={"/dungeon": [Msg(weak, s.RADAR_BUTTONS)]},
        on_click={
            "Войти #3": [difficulty()],
            "Обычная": [[Msg(s.STARTED), Msg(s.REPORT)]],
        },
    )
    assert asyncio.run(run_cycle(chat)) is True
    assert chat.clicked == ["Войти #3", "Обычная"]


def test_cycle_discovers_all_radar_gates_and_records_report(tmp_path):
    database = DungeonDatabase(tmp_path / "dungeons.json")
    chat = FakeChat(
        on_send={"/dungeon": [radar()]},
        on_click={"Войти #1": [difficulty()],
                  "Обычная": [[Msg(s.STARTED), Msg(s.REPORT)]]},
    )
    chat.dungeon_db = database
    chat.name = "account-1"

    assert asyncio.run(run_cycle(chat)) is True

    catalog = database.data["dungeons"]["A"]
    assert "Обсерватория Чёрного Солнца" in catalog
    assert "Загадочная библиотека" in catalog
    assert database.data["dungeons"]["B"]["Багровая пустошь"]["runs"] == 0
    assert catalog["Загадочная библиотека"]["runs"] == 1


def test_profile_uses_hot_springs_when_button_is_available():
    from dungeon.recovery import read_profile

    before = Msg("Профиль охотника\nHP: 4/190", ["Источники", "Инвентарь"])
    source_menu = Msg(
        "♨️ ГОРЯЧИЕ ИСТОЧНИКИ • ВОССТАНОВЛЕНИЕ\n"
        "Текущая травма: Лёгкая\nВ горячих водах: 3м 53с",
        ["Начать восстановление", "Назад к профилю"],
    )
    active = Msg(
        "♨️ ГОРЯЧИЕ ИСТОЧНИКИ • ВОССТАНОВЛЕНИЕ\n"
        "Активный сеанс: 1 из 1\nОсталось времени: 0с",
        ["Покинуть источники", "Назад к профилю"],
    )
    completed = Msg(
        "Восстановление завершено. Травма полностью излечена.\n"
        "❤️ Восстановлено HP: +34\n⚡ Восстановлено энергии: +23"
    )
    after = Msg("Профиль охотника\nHP: 190/190", ["Инвентарь"])
    chat = FakeChat(
        on_send={"/profile": [before, after]},
        on_click={
            "Источники": [source_menu],
            "Начать восстановление": [[active, completed]],
        },
    )

    result = asyncio.run(read_profile(chat))

    assert "HP: 190/190" in result
    assert chat.clicked == ["Источники", "Начать восстановление"]
    assert chat.sent == ["/profile", "/profile"]


def test_profile_without_sources_does_not_start_recovery():
    from dungeon.recovery import read_profile

    profile = Msg("Профиль охотника\nHP: 190/190", ["Инвентарь"])
    chat = FakeChat(on_send={"/profile": [profile]})

    assert asyncio.run(read_profile(chat)) == profile.raw_text
    assert chat.clicked == []
    assert chat.sent == ["/profile"]
