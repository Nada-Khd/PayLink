from datetime import datetime
from decimal import Decimal

import pytest

import app.fraud.chain as fraud

NOW = datetime(2026, 12, 13, 12, 0, 0)


def setup_fraud_helpers(monkeypatch, verification_level="BASIC"):
    user = {
        "id": 1,
        "verification_level": verification_level,
        "status": "ACTIVE",
        "blocked_until": None,
        "block_reason": None,
    }

    settings = {
        "basic_daily_limit": Decimal("5000.00"),
        "verified_daily_limit": Decimal("30000.00"),
        "velocity_max_payments": 5,
        "velocity_window_seconds": 60,
        "block_duration_minutes": 10,
    }

    monkeypatch.setattr(
        fraud, "get_user_profile", lambda connection, user_id: user
    )
    monkeypatch.setattr(
        fraud, "get_fraud_settings", lambda connection: settings
    )
    monkeypatch.setattr(
        fraud, "get_daily_payment_total",
        lambda connection, user_id, now: Decimal("0.00")
    )
    monkeypatch.setattr(
        fraud, "get_recent_payment_count",
        lambda connection, user_id, now, window: 0
    )

    return user, settings


def test_valid_payment_passes_all_checks(monkeypatch):
    setup_fraud_helpers(monkeypatch)

    result = fraud.check_payment_fraud(
        None, 1, Decimal("100.00"), NOW
    )

    assert result == {"allowed": True, "reason": None}


def test_missing_user_is_rejected(monkeypatch):
    monkeypatch.setattr(
        fraud, "get_user_profile",
        lambda connection, user_id: None
    )

    result = fraud.check_payment_fraud(None, 999, 100, NOW)

    assert result["allowed"] is False
    assert result["reason"] == "USER_NOT_FOUND"


def test_inactive_account_is_rejected(monkeypatch):
    user, _ = setup_fraud_helpers(monkeypatch)
    user["status"] = "INACTIVE"

    result = fraud.check_payment_fraud(None, 1, 100, NOW)

    assert result["allowed"] is False
    assert result["reason"] == "ACCOUNT_INACTIVE"


def test_daily_limit_is_enforced(monkeypatch):
    setup_fraud_helpers(monkeypatch)

    monkeypatch.setattr(
        fraud, "get_daily_payment_total",
        lambda connection, user_id, now: Decimal("4900.00")
    )

    result = fraud.check_payment_fraud(None, 1, 200, NOW)

    assert result["allowed"] is False
    assert result["reason"] == "DAILY_LIMIT_EXCEEDED"


def test_verified_account_has_higher_daily_limit(monkeypatch):
    setup_fraud_helpers(monkeypatch, "VERIFIED")

    monkeypatch.setattr(
        fraud, "get_daily_payment_total",
        lambda connection, user_id, now: Decimal("29000.00")
    )

    result = fraud.check_payment_fraud(None, 1, 500, NOW)

    assert result == {"allowed": True, "reason": None}


def test_velocity_limit_blocks_account(monkeypatch):
    _user, _ = setup_fraud_helpers(monkeypatch)
    blocked = {}

    monkeypatch.setattr(
        fraud, "get_recent_payment_count",
        lambda connection, user_id, now, window: 5
    )

    def fake_block(connection, user_id, now, duration, reason):
        blocked["user_id"] = user_id
        blocked["duration"] = duration
        blocked["reason"] = reason

    monkeypatch.setattr(fraud, "block_user", fake_block)

    result = fraud.check_payment_fraud(None, 1, 100, NOW)

    assert result["allowed"] is False
    assert result["reason"] == "PAYMENT_VELOCITY_EXCEEDED"
    assert blocked["user_id"] == 1
    assert blocked["duration"] == 10
    assert blocked["reason"] == "PAYMENT_VELOCITY_EXCEEDED"

@pytest.mark.parametrize(
    "amount",
    [0, -10, "NaN", "Infinity", "abc", None]
)

def test_invalid_payment_total_is_rejected(amount):
    result = fraud.check_payment_fraud(None, 1, amount, NOW)

    assert result["allowed"] is False
    assert result["reason"] == "INVALID_PAYMENT_TOTAL"

def test_already_blocked_account_is_rejected(monkeypatch):
    user, _ = setup_fraud_helpers(monkeypatch)
    user["blocked_until"] = datetime(2026, 12, 13, 12, 10, 0)
    user["block_reason"] = "PAYMENT_VELOCITY_EXCEEDED"

    result = fraud.check_payment_fraud(None, 1, 100, NOW)

    assert result["allowed"] is False
    assert result["reason"] == "PAYMENT_VELOCITY_EXCEEDED"


def test_payment_at_exact_daily_limit_is_allowed(monkeypatch):
    setup_fraud_helpers(monkeypatch)

    monkeypatch.setattr(
        fraud, "get_daily_payment_total",
        lambda connection, user_id, now: Decimal("4900.00")
    )

    result = fraud.check_payment_fraud(None, 1, 100, NOW)

    assert result == {"allowed": True, "reason": None}


def test_four_recent_payments_do_not_trigger_velocity_block(monkeypatch):
    setup_fraud_helpers(monkeypatch)

    monkeypatch.setattr(
        fraud, "get_recent_payment_count",
        lambda connection, user_id, now, window: 4
    )

    result = fraud.check_payment_fraud(None, 1, 100, NOW)

    assert result == {"allowed": True, "reason": None}
