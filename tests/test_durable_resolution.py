from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest

from app.payments import unknown_resolution as service


@pytest.fixture
def dependencies(monkeypatch):

    repository = MagicMock()
    resolution = MagicMock()
    wallet = MagicMock()
    adapter = MagicMock()
    factory = MagicMock(return_value=adapter)
    hold = MagicMock(return_value="ACTIVE")
    callback = MagicMock(return_value=None)
    refund = MagicMock()

    payment = {
        "id": 123,
        "state": "UNKNOWN",
        "reference": "PAY-TEST",
        "biller_code": "ELECTROCO",
        "query_attempts": 0
    }

    repository.payment_processing_lock.return_value = (
        nullcontext()
    )

    repository.get_payment_context.return_value = payment
    repository.is_unknown_query_due.return_value = True

    repository.transition_payment.return_value = {
        **payment,
        "state": "COMPLETED"
    }

    resolution.get_confirmed_result.return_value = None

    wallet.capture_held_funds.return_value = {
        "success": True
    }

    refund.return_value = {
        "success": True,
        "funds_released": True,
        "payment": {
            **payment,
            "state": "REFUNDED"
        }
    }

    monkeypatch.setattr(
        service, "payment_repository", repository
    )

    monkeypatch.setattr(
        service, "resolution_repository", resolution
    )

    monkeypatch.setattr(
        service, "wallet_module", wallet
    )

    monkeypatch.setattr(
        service, "create_biller_adapter", factory
    )

    monkeypatch.setattr(
        service, "get_hold_status", hold
    )

    monkeypatch.setattr(
        service, "get_recorded_callback_result", callback
    )

    monkeypatch.setattr(
        service, "_release_and_fail", refund
    )

    return {
        "repository": repository,
        "resolution": resolution,
        "wallet": wallet,
        "adapter": adapter,
        "factory": factory,
        "hold": hold,
        "callback": callback,
        "refund": refund,
        "payment": payment
    }


def test_success_query_is_persisted_before_capture(dependencies):

    d = dependencies

    d["adapter"].query_status.return_value.status = "SUCCESS"

    def capture(payment_id):

        d["resolution"].record_confirmed_result.assert_called_once_with(
            payment_id,
            "SUCCESS",
            "STATUS_QUERY"
        )

        return {"success": True}

    d["wallet"].capture_held_funds.side_effect = capture

    result = service.resolve_unknown_payment(123)

    assert result["resolved"]


def test_failed_query_is_persisted_before_refund(dependencies):

    d = dependencies

    d["adapter"].query_status.return_value.status = "FAILED"

    def refund(payment_id, reason, state):

        d["resolution"].record_confirmed_result.assert_called_once_with(
            payment_id,
            "FAILED",
            "STATUS_QUERY"
        )

        return {
            "funds_released": True,
            "payment": {"state": "REFUNDED"}
        }

    d["refund"].side_effect = refund

    result = service.resolve_unknown_payment(123)

    assert result["resolved"]


@pytest.mark.parametrize(
    "hold_status",
    ["ACTIVE", "CAPTURED"]
)
def test_recover_confirmed_success(dependencies, hold_status):

    d = dependencies

    d["hold"].return_value = hold_status

    d["resolution"].get_confirmed_result.return_value = {
        "confirmed_biller_result": "SUCCESS"
    }

    result = service.recover_confirmed_payment(123)

    assert result["resolved"]

    d["wallet"].capture_held_funds.assert_called_once_with(123)
    d["factory"].assert_not_called()


@pytest.mark.parametrize(
    "state",
    ["UNKNOWN", "SENT_TO_BILLER", "FAILED"]
)
@pytest.mark.parametrize(
    "hold_status",
    ["ACTIVE", "RELEASED"]
)
def test_recover_confirmed_failure(
    dependencies,
    state,
    hold_status
):

    d = dependencies

    d["payment"]["state"] = state
    d["hold"].return_value = hold_status

    d["resolution"].get_confirmed_result.return_value = {
        "confirmed_biller_result": "FAILED"
    }

    result = service.recover_confirmed_payment(123)

    assert result["resolved"]

    d["refund"].assert_called_once()
    d["factory"].assert_not_called()


def test_confirmed_result_does_not_require_due_query(dependencies):

    d = dependencies

    d["repository"].is_unknown_query_due.return_value = False

    d["resolution"].get_confirmed_result.return_value = {
        "confirmed_biller_result": "SUCCESS"
    }

    result = service.resolve_unknown_payment(123)

    assert result["resolved"]

    d["factory"].assert_not_called()


def test_persistence_failure_prevents_capture(dependencies):

    d = dependencies

    d["adapter"].query_status.return_value.status = "SUCCESS"

    d["resolution"].record_confirmed_result.side_effect = (
        RuntimeError("Database unavailable.")
    )

    with pytest.raises(RuntimeError, match="Database unavailable"):

        service.resolve_unknown_payment(123)

    d["wallet"].capture_held_funds.assert_not_called()


def test_persistence_failure_prevents_refund(dependencies):

    d = dependencies

    d["adapter"].query_status.return_value.status = "FAILED"

    d["resolution"].record_confirmed_result.side_effect = (
        RuntimeError("Database unavailable.")
    )

    with pytest.raises(RuntimeError, match="Database unavailable"):

        service.resolve_unknown_payment(123)

    d["refund"].assert_not_called()


def test_conflicting_success_hold(dependencies):

    d = dependencies

    d["hold"].return_value = "RELEASED"

    d["resolution"].get_confirmed_result.return_value = {
        "confirmed_biller_result": "SUCCESS"
    }

    with pytest.raises(RuntimeError, match="conflicts"):

        service.recover_confirmed_payment(123)

    d["wallet"].capture_held_funds.assert_not_called()


def test_conflicting_failure_hold(dependencies):

    d = dependencies

    d["hold"].return_value = "CAPTURED"

    d["resolution"].get_confirmed_result.return_value = {
        "confirmed_biller_result": "FAILED"
    }

    with pytest.raises(RuntimeError, match="conflicts"):

        service.recover_confirmed_payment(123)

    d["refund"].assert_not_called()


def test_no_confirmed_result(dependencies):

    result = service.recover_confirmed_payment(123)

    assert result["skipped"]


@pytest.mark.parametrize(
    ("state", "outcome"),
    [
        ("COMPLETED", "SUCCESS"),
        ("REFUNDED", "FAILED")
    ]
)
def test_already_resolved(
    dependencies,
    state,
    outcome
):

    d = dependencies

    d["payment"]["state"] = state

    d["resolution"].get_confirmed_result.return_value = {
        "confirmed_biller_result": outcome
    }

    result = service.recover_confirmed_payment(123)

    assert result["skipped"]

    d["wallet"].capture_held_funds.assert_not_called()
    d["refund"].assert_not_called()


def test_recover_legacy_callback(dependencies):

    d = dependencies

    d["callback"].return_value = "SUCCESS"

    result = service.resolve_unknown_payment(123)

    assert result["resolved"]

    d["resolution"].record_confirmed_result.assert_called_once_with(
        123,
        "SUCCESS",
        "CALLBACK"
    )

    d["factory"].assert_not_called()