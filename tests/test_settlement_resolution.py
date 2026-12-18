from contextlib import nullcontext
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.payments import settlement_resolution as module


@pytest.fixture
def dependencies(monkeypatch):
    payments = MagicMock()
    resolutions = MagicMock()
    recovery = MagicMock()

    payments.payment_processing_lock.return_value = nullcontext()

    payments.get_payment_context.return_value = {
        "id": 123,
        "biller_id": 5,
        "reference": "PAY-123",
        "amount": Decimal("100.00"),
        "state": "UNKNOWN",
    }

    resolutions.get_confirmed_result.return_value = None
    recovery.get_recorded_callback_result.return_value = None
    recovery.get_hold_status.return_value = "ACTIVE"

    recovery.recover_confirmed_payment.return_value = {
        "success": True,
        "resolved": True,
    }

    monkeypatch.setattr(module, "payment_repository", payments)
    monkeypatch.setattr(module, "resolution_repository", resolutions)
    monkeypatch.setattr(module, "unknown_resolution", recovery)

    return payments, resolutions, recovery


def resolve(**overrides):
    arguments = {
        "payment_id": 123,
        "biller_id": 5,
        "reference": "PAY-123",
        "amount": Decimal("100.00"),
        "result": "SUCCESS",
    }

    arguments.update(overrides)

    return module.resolve_from_settlement(**arguments)


@pytest.mark.parametrize("result", ["SUCCESS", "FAILED"])
def test_confirmed_settlement(dependencies, result):
    payments, resolutions, recovery = dependencies

    response = resolve(result=result)

    assert response["success"]
    assert response["resolved"]

    payments.payment_processing_lock.assert_called_once_with(123)

    resolutions.record_confirmed_result.assert_called_once_with(
        123,
        result,
        "SETTLEMENT",
    )

    recovery.recover_confirmed_payment.assert_called_once_with(123)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("biller_id", 99),
        ("reference", "WRONG"),
        ("amount", Decimal("200.00")),
        ("amount", Decimal("0.00")),
        ("amount", Decimal("-10.00")),
        ("amount", Decimal("NaN")),
        ("amount", "100.00"),
        ("result", "UNKNOWN"),
    ],
)
def test_invalid_settlement(dependencies, field, value):
    _, resolutions, recovery = dependencies

    expected_error = (
        TypeError
        if field == "amount" and not isinstance(value, Decimal)
        else ValueError
    )

    with pytest.raises(expected_error):
        resolve(**{field: value})

    resolutions.record_confirmed_result.assert_not_called()
    recovery.recover_confirmed_payment.assert_not_called()


@pytest.mark.parametrize(
    "state",
    [
        "COMPLETED",
        "FAILED",
        "REFUNDED",
        "REJECTED",
        "INITIATED",
        "FUNDS_HELD",
        "SENT_TO_BILLER",
    ],
)
def test_non_unknown_payment(dependencies, state):
    payments, resolutions, recovery = dependencies

    payments.get_payment_context.return_value["state"] = state

    response = resolve()

    assert response["skipped"]
    assert not response["resolved"]

    resolutions.record_confirmed_result.assert_not_called()
    recovery.recover_confirmed_payment.assert_not_called()


def test_missing_payment(dependencies):
    payments, resolutions, recovery = dependencies

    payments.get_payment_context.return_value = None

    with pytest.raises(ValueError, match="Payment not found"):
        resolve()

    resolutions.record_confirmed_result.assert_not_called()
    recovery.recover_confirmed_payment.assert_not_called()


def test_conflicting_confirmed_result(dependencies):
    _, resolutions, recovery = dependencies

    resolutions.get_confirmed_result.return_value = {
        "confirmed_biller_result": "FAILED",
    }

    with pytest.raises(ValueError, match="conflicts"):
        resolve()

    resolutions.record_confirmed_result.assert_not_called()
    recovery.recover_confirmed_payment.assert_not_called()


def test_matching_confirmed_result(dependencies):
    _, resolutions, recovery = dependencies

    resolutions.get_confirmed_result.return_value = {
        "confirmed_biller_result": "SUCCESS",
    }

    response = resolve()

    assert response["resolved"]
    recovery.recover_confirmed_payment.assert_called_once_with(123)


def test_conflicting_callback(dependencies):
    _, resolutions, recovery = dependencies

    recovery.get_recorded_callback_result.return_value = "FAILED"

    with pytest.raises(ValueError, match="callback"):
        resolve()

    resolutions.record_confirmed_result.assert_not_called()
    recovery.recover_confirmed_payment.assert_not_called()


@pytest.mark.parametrize(
    ("result", "hold_status"),
    [
        ("SUCCESS", "RELEASED"),
        ("FAILED", "CAPTURED"),
        ("SUCCESS", None),
        ("FAILED", None),
    ],
)
def test_invalid_wallet_hold(dependencies, result, hold_status):
    _, resolutions, recovery = dependencies

    recovery.get_hold_status.return_value = hold_status

    with pytest.raises(RuntimeError, match="wallet hold"):
        resolve(result=result)

    resolutions.record_confirmed_result.assert_not_called()
    recovery.recover_confirmed_payment.assert_not_called()


@pytest.mark.parametrize(
    ("result", "hold_status"),
    [
        ("SUCCESS", "CAPTURED"),
        ("FAILED", "RELEASED"),
    ],
)
def test_recoverable_wallet_hold(dependencies, result, hold_status):
    _, _, recovery = dependencies

    recovery.get_hold_status.return_value = hold_status

    response = resolve(result=result)

    assert response["resolved"]
    recovery.recover_confirmed_payment.assert_called_once_with(123)