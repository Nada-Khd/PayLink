from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.payments import unknown_resolution as service


@pytest.fixture
def dependencies(monkeypatch):

    repository = MagicMock()
    resolution = MagicMock()

    resolution.get_confirmed_result.return_value = None

    wallet = MagicMock()
    adapter = MagicMock()
    factory = MagicMock(return_value=adapter)

    repository.payment_processing_lock.return_value = (
        nullcontext()
    )

    repository.get_payment_context.return_value = {
        "id": 123,
        "state": "UNKNOWN",
        "reference": "PAY-TEST",
        "biller_code": "ELECTROCO",
        "query_attempts": 0
    }

    repository.is_unknown_query_due.return_value = True

    repository.transition_payment.return_value = {
        "id": 123,
        "state": "COMPLETED"
    }

    repository.record_unresolved_query.return_value = True

    repository.get_payment_by_id.return_value = {
        "id": 123,
        "state": "UNKNOWN",
        "query_attempts": 1
    }

    wallet.capture_held_funds.return_value = {
        "success": True
    }

    hold = MagicMock(return_value="ACTIVE")

    callback = MagicMock(return_value=None)

    refund = MagicMock(return_value={
        "success": True,
        "funds_released": True,
        "payment": {
            "id": 123,
            "state": "REFUNDED"
        }
    })

    monkeypatch.setattr(
        service,
        "payment_repository",
        repository
    )

    monkeypatch.setattr(
        service,
        "resolution_repository",
        resolution
    )

    monkeypatch.setattr(
        service,
        "wallet_module",
        wallet
    )

    monkeypatch.setattr(
        service,
        "create_biller_adapter",
        factory
    )

    monkeypatch.setattr(
        service,
        "get_hold_status",
        hold
    )

    monkeypatch.setattr(
        service,
        "get_recorded_callback_result",
        callback
    )

    monkeypatch.setattr(
        service,
        "_release_and_fail",
        refund
    )

    return SimpleNamespace(
        repository=repository,
        resolution=resolution,
        wallet=wallet,
        adapter=adapter,
        factory=factory,
        hold=hold,
        callback=callback,
        refund=refund
    )


def test_successful_resolution(dependencies):

    d = dependencies

    d.adapter.query_status.return_value = (
        SimpleNamespace(status="SUCCESS")
    )

    result = service.resolve_unknown_payment(123)

    assert result["success"]
    assert result["resolved"]
    assert result["payment"]["state"] == "COMPLETED"

    d.repository.payment_processing_lock.assert_called_once_with(123)

    d.adapter.query_status.assert_called_once_with(
        "PAY-TEST"
    )

    d.wallet.capture_held_funds.assert_called_once_with(123)

    d.adapter.pay.assert_not_called()
    d.refund.assert_not_called()

    d.repository.record_unresolved_query.assert_not_called()


def test_failed_resolution(dependencies):

    d = dependencies

    d.adapter.query_status.return_value = (
        SimpleNamespace(status="FAILED")
    )

    result = service.resolve_unknown_payment(123)

    assert result["success"]
    assert result["resolved"]
    assert result["payment"]["state"] == "REFUNDED"

    d.refund.assert_called_once()
    d.wallet.capture_held_funds.assert_not_called()
    d.adapter.pay.assert_not_called()


@pytest.mark.parametrize(
    "status",
    ["UNKNOWN", "PENDING", "PROCESSING", "ACCEPTED"]
)
def test_unresolved_query(dependencies, status):

    d = dependencies

    d.adapter.query_status.return_value = (
        SimpleNamespace(status=status)
    )

    result = service.resolve_unknown_payment(123)

    assert result["success"]
    assert not result["resolved"]
    assert not result["exhausted"]

    d.repository.record_unresolved_query.assert_called_once_with(123)

    d.wallet.capture_held_funds.assert_not_called()
    d.refund.assert_not_called()
    d.adapter.pay.assert_not_called()


def test_query_attempts_exhausted(dependencies):

    d = dependencies

    d.adapter.query_status.return_value = (
        SimpleNamespace(status="UNKNOWN")
    )

    d.repository.get_payment_by_id.return_value = {
        "id": 123,
        "state": "UNKNOWN",
        "query_attempts": 3,
        "next_query_at": None
    }

    result = service.resolve_unknown_payment(123)

    assert result["success"]
    assert not result["resolved"]
    assert result["exhausted"]

    d.wallet.capture_held_funds.assert_not_called()
    d.refund.assert_not_called()


@pytest.mark.parametrize(
    "state",
    ["COMPLETED", "REFUNDED", "REJECTED", "FAILED"]
)
def test_already_resolved(dependencies, state):

    d = dependencies

    d.repository.get_payment_context.return_value[
        "state"
    ] = state

    result = service.resolve_unknown_payment(123)

    assert result["skipped"]

    d.factory.assert_not_called()
    d.wallet.capture_held_funds.assert_not_called()
    d.refund.assert_not_called()


def test_query_not_due(dependencies):

    d = dependencies

    d.repository.is_unknown_query_due.return_value = False

    result = service.resolve_unknown_payment(123)

    assert result["skipped"]

    d.factory.assert_not_called()


def test_payment_not_found(dependencies):

    dependencies.repository.get_payment_context.return_value = None

    with pytest.raises(ValueError, match="Payment not found"):
        service.resolve_unknown_payment(123)


def test_query_exception(dependencies):

    d = dependencies

    d.adapter.query_status.side_effect = TimeoutError(
        "Simulated timeout"
    )

    result = service.resolve_unknown_payment(123)

    assert not result["resolved"]

    d.repository.record_unresolved_query.assert_called_once_with(123)

    d.refund.assert_not_called()


def test_capture_failure(dependencies):

    d = dependencies

    d.adapter.query_status.return_value = (
        SimpleNamespace(status="SUCCESS")
    )

    d.wallet.capture_held_funds.return_value = {
        "success": False
    }

    with pytest.raises(
        RuntimeError,
        match="Wallet capture needs recovery"
    ):
        service.resolve_unknown_payment(123)

    d.repository.transition_payment.assert_not_called()

    d.repository.record_unresolved_query.assert_not_called()

    d.refund.assert_not_called()


def test_refund_failure(dependencies):

    d = dependencies

    d.adapter.query_status.return_value = (
        SimpleNamespace(status="FAILED")
    )

    d.refund.return_value = {
        "funds_released": False
    }

    with pytest.raises(
        RuntimeError,
        match="Wallet refund needs recovery"
    ):
        service.resolve_unknown_payment(123)


def test_recover_captured_hold(dependencies):

    d = dependencies

    d.hold.return_value = "CAPTURED"

    result = service.resolve_unknown_payment(123)

    assert result["resolved"]

    d.wallet.capture_held_funds.assert_called_once_with(123)

    d.factory.assert_not_called()
    d.refund.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [None, "RELEASED"]
)
def test_unexpected_hold(dependencies, status):

    d = dependencies

    d.hold.return_value = status

    with pytest.raises(
        RuntimeError,
        match="Unexpected wallet hold status"
    ):
        service.resolve_unknown_payment(123)

    d.factory.assert_not_called()
    d.refund.assert_not_called()


def test_recover_success_callback(dependencies):

    d = dependencies

    d.callback.return_value = "SUCCESS"

    result = service.resolve_unknown_payment(123)

    assert result["resolved"]

    d.wallet.capture_held_funds.assert_called_once_with(123)

    d.factory.assert_not_called()


def test_recover_failed_callback(dependencies):

    d = dependencies

    d.callback.return_value = "FAILED"

    result = service.resolve_unknown_payment(123)

    assert result["resolved"]

    d.refund.assert_called_once()
    d.factory.assert_not_called()


def test_conflicting_capture_result(dependencies):

    d = dependencies

    d.hold.return_value = "CAPTURED"
    d.callback.return_value = "FAILED"

    with pytest.raises(
        RuntimeError,
        match="Captured funds conflict"
    ):
        service.resolve_unknown_payment(123)

    d.refund.assert_not_called()
    d.factory.assert_not_called()


def test_unresolved_recording_failure(dependencies):

    d = dependencies

    d.adapter.query_status.return_value = (
        SimpleNamespace(status="UNKNOWN")
    )

    d.repository.record_unresolved_query.return_value = False

    with pytest.raises(
        RuntimeError,
        match="Could not record"
    ):
        service.resolve_unknown_payment(123)