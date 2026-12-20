import pytest

from economy.accounts import (
    PRIMARY_ACCOUNT,
    TRADE_USERNAMES,
    trade_username,
    validate_trade_accounts,
)


def test_primary_account_and_usernames_are_configured():
    assert PRIMARY_ACCOUNT == "kerdor"
    assert TRADE_USERNAMES == {
        "kerdor": "@kerd0r",
        "anya": "@ang3sg1rl",
        "lex": "@goodxuwa",
    }


def test_trade_username_returns_exact_tag():
    assert trade_username("anya") == "@ang3sg1rl"


def test_unknown_account_username_is_rejected():
    with pytest.raises(ValueError, match="не задан Telegram-тег"):
        trade_username("unknown")


def test_validation_requires_primary_and_all_connected_accounts():
    validate_trade_accounts(["kerdor", "anya", "lex"])
    with pytest.raises(ValueError, match="не подключён"):
        validate_trade_accounts(["anya", "lex"])
    with pytest.raises(ValueError, match="Не заданы Telegram-теги"):
        validate_trade_accounts(["kerdor", "anya", "other"])
