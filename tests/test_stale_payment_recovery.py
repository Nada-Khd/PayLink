from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.payments import stale_payment_recovery as service


@pytest.fixture
def dependencies(monkeypatch):

    repository = MagicMock()
    stale = MagicMock()

    repository.payment_processing_lock.return_value = (
        nullcontext()
    )

    repository.get_payment_context.return_value = {
        "id": 123,
        "state": "SENT_TO_BILLER",
        "reference": "PAY-TEST"
    }

    repository.mark_payment_unknown.return_value = {
        "id": 123,
        "state": "UNKNOWN",
        "query_attempts": 0
    }

    stale.is_sent_payment_stale.return_value = True

    monkeypatch.setattr(
        service,
        "payment_repository",
        repository
    )

    monkeypatch.setattr(
        service,
        "stale_payment_repository",
        stale
    )

    return SimpleNamespace(
        repository=repository,
        stale=stale
    )


def test_schedule_stale_payment(dependencies):

    d = dependencies

    result = service.recover_stale_sent_payment(123)

    assert result["success"]
    assert result["scheduled"]
    assert not result["skipped"]

    assert result["payment"]["state"] == "UNKNOWN"

    d.repository.mark_payment_unknown.assert_called_once_with(
        123,
        "Biller confirmation was not received in time."
    )


def test_payment_lock_used(dependencies):

    d = dependencies

    service.recover_stale_sent_payment(123)

    d.repository.payment_processing_lock.assert_called_once_with(
        123
    )


def test_eligibility_rechecked(dependencies):

    d = dependencies

    service.recover_stale_sent_payment(
        123,
        wait_seconds=120
    )

    d.stale.is_sent_payment_stale.assert_called_once_with(
        123,
        120
    )


def test_recent_payment_skipped(dependencies):

    d = dependencies

    d.stale.is_sent_payment_stale.return_value = False

    result = service.recover_stale_sent_payment(123)

    assert result["skipped"]
    assert not result["scheduled"]

    d.repository.mark_payment_unknown.assert_not_called()


@pytest.mark.parametrize(
    "state",
    [
        "COMPLETED",
        "REFUNDED",
        "FAILED",
        "REJECTED",
        "UNKNOWN"
    ]
)
def test_changed_state_skipped(dependencies, state):

    d = dependencies

    d.repository.get_payment_context.return_value[
        "state"
    ] = state

    d.stale.is_sent_payment_stale.return_value = False

    result = service.recover_stale_sent_payment(123)

    assert result["skipped"]

    d.repository.mark_payment_unknown.assert_not_called()


def test_confirmed_payment_skipped(dependencies):

    d = dependencies

    d.repository.get_payment_context.return_value[
        "confirmed_biller_result"
    ] = "SUCCESS"

    d.stale.is_sent_payment_stale.return_value = False

    result = service.recover_stale_sent_payment(123)

    assert result["skipped"]

    d.repository.mark_payment_unknown.assert_not_called()


def test_missing_payment(dependencies):

    d = dependencies

    d.repository.get_payment_context.return_value = None

    with pytest.raises(ValueError, match="Payment not found"):

        service.recover_stale_sent_payment(123)

    d.repository.mark_payment_unknown.assert_not_called()


def test_lock_failure_prevents_update(dependencies):

    d = dependencies

    d.repository.payment_processing_lock.side_effect = (
        RuntimeError("Lock unavailable.")
    )

    with pytest.raises(RuntimeError, match="Lock unavailable"):

        service.recover_stale_sent_payment(123)

    d.repository.mark_payment_unknown.assert_not_called()

    d.stale.is_sent_payment_stale.assert_not_called()


def test_repeated_recovery(dependencies):

    d = dependencies

    d.stale.is_sent_payment_stale.side_effect = [
        True,
        False
    ]

    first = service.recover_stale_sent_payment(123)
    second = service.recover_stale_sent_payment(123)

    assert first["scheduled"]
    assert second["skipped"]

    d.repository.mark_payment_unknown.assert_called_once()


def test_database_failure_propagates(dependencies):

    d = dependencies

    d.repository.mark_payment_unknown.side_effect = (
        RuntimeError("Database unavailable.")
    )

    with pytest.raises(
        RuntimeError,
        match="Database unavailable"
    ):

        service.recover_stale_sent_payment(123)