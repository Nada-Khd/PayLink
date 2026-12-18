from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.payments import resolution_worker as module


@pytest.fixture
def dependencies(monkeypatch):

    resolution = MagicMock()
    stale_repository = MagicMock()
    stale_recovery = MagicMock()
    unknown = MagicMock()
    payments = MagicMock()

    resolution.get_pending_resolutions.return_value = []

    stale_repository.get_stale_sent_payments.return_value = []

    payments.get_due_unknown_payments.return_value = []

    unknown.recover_confirmed_payment.return_value = {
        "success": True,
        "resolved": True
    }

    stale_recovery.recover_stale_sent_payment.return_value = {
        "success": True,
        "scheduled": True
    }

    unknown.resolve_unknown_payment.return_value = {
        "success": True,
        "resolved": True
    }

    monkeypatch.setattr(
        module,
        "resolution_repository",
        resolution
    )

    monkeypatch.setattr(
        module,
        "stale_payment_repository",
        stale_repository
    )

    monkeypatch.setattr(
        module,
        "stale_payment_recovery",
        stale_recovery
    )

    monkeypatch.setattr(
        module,
        "unknown_resolution",
        unknown
    )

    monkeypatch.setattr(
        module,
        "payment_repository",
        payments
    )

    return SimpleNamespace(
        worker=module.PaymentResolutionWorker(),
        resolution=resolution,
        stale_repository=stale_repository,
        stale_recovery=stale_recovery,
        unknown=unknown,
        payments=payments
    )


def test_empty_cycle(dependencies):

    result = dependencies.worker.process_once()

    assert result == {
        "recovered": 0,
        "scheduled": 0,
        "queried": 0
    }


def test_confirmed_recovery(dependencies):

    d = dependencies

    d.resolution.get_pending_resolutions.return_value = [
        {"payment_id": 123},
        {"payment_id": 124}
    ]

    result = d.worker.recover_confirmed_payments()

    assert result == 2

    assert (
        d.unknown.recover_confirmed_payment.call_count
        == 2
    )


def test_stale_recovery(dependencies):

    d = dependencies

    d.stale_repository.get_stale_sent_payments.return_value = [
        {"payment_id": 123}
    ]

    result = d.worker.schedule_stale_payments()

    assert result == 1

    d.stale_recovery.recover_stale_sent_payment.assert_called_once_with(
        123,
        wait_seconds=60
    )


def test_due_query(dependencies):

    d = dependencies

    d.payments.get_due_unknown_payments.return_value = [
        {"payment_id": 123}
    ]

    result = d.worker.resolve_due_payments()

    assert result == 1

    d.unknown.resolve_unknown_payment.assert_called_once_with(
        123
    )


def test_full_cycle(dependencies):

    d = dependencies

    d.resolution.get_pending_resolutions.return_value = [
        {"payment_id": 123}
    ]

    d.stale_repository.get_stale_sent_payments.return_value = [
        {"payment_id": 124}
    ]

    d.payments.get_due_unknown_payments.return_value = [
        {"payment_id": 125}
    ]

    result = d.worker.process_once()

    assert result == {
        "recovered": 1,
        "scheduled": 1,
        "queried": 1
    }


def test_processing_order(dependencies):

    d = dependencies

    order = []

    def recover():

        order.append("recover")

        return 1

    def schedule():

        order.append("schedule")

        return 1

    def query():

        order.append("query")

        return 1

    d.worker.recover_confirmed_payments = recover
    d.worker.schedule_stale_payments = schedule
    d.worker.resolve_due_payments = query

    d.worker.process_once()

    assert order == [
        "recover",
        "schedule",
        "query"
    ]


def test_failed_payment_does_not_stop_batch(dependencies):

    d = dependencies

    d.resolution.get_pending_resolutions.return_value = [
        {"payment_id": 123},
        {"payment_id": 124}
    ]

    d.unknown.recover_confirmed_payment.side_effect = [
        RuntimeError("Simulated wallet failure."),
        {"success": True, "resolved": True}
    ]

    result = d.worker.recover_confirmed_payments()

    assert result == 1

    assert (
        d.unknown.recover_confirmed_payment.call_count
        == 2
    )


def test_loader_failure_does_not_stop_cycle(dependencies):

    d = dependencies

    d.resolution.get_pending_resolutions.side_effect = (
        RuntimeError("Database unavailable.")
    )

    d.stale_repository.get_stale_sent_payments.return_value = [
        {"payment_id": 124}
    ]

    d.payments.get_due_unknown_payments.return_value = [
        {"payment_id": 125}
    ]

    result = d.worker.process_once()

    assert result == {
        "recovered": 0,
        "scheduled": 1,
        "queried": 1
    }


def test_skipped_payment_not_counted(dependencies):

    d = dependencies

    d.resolution.get_pending_resolutions.return_value = [
        {"payment_id": 123}
    ]

    d.unknown.recover_confirmed_payment.return_value = {
        "success": True,
        "skipped": True
    }

    assert d.worker.recover_confirmed_payments() == 0


def test_unsuccessful_payment_not_counted(dependencies):

    d = dependencies

    d.unknown.recover_confirmed_payment.return_value = {
        "success": False
    }

    d.resolution.get_pending_resolutions.return_value = [
        {"payment_id": 123}
    ]

    assert d.worker.recover_confirmed_payments() == 0


def test_unresolved_query_counted(dependencies):

    d = dependencies

    d.payments.get_due_unknown_payments.return_value = [
        {"payment_id": 123}
    ]

    d.unknown.resolve_unknown_payment.return_value = {
        "success": True,
        "resolved": False,
        "exhausted": False
    }

    assert d.worker.resolve_due_payments() == 1


def test_exhausted_query_counted(dependencies):

    d = dependencies

    d.payments.get_due_unknown_payments.return_value = [
        {"payment_id": 123}
    ]

    d.unknown.resolve_unknown_payment.return_value = {
        "success": True,
        "resolved": False,
        "exhausted": True
    }

    assert d.worker.resolve_due_payments() == 1


def test_custom_configuration(dependencies):

    d = dependencies

    worker = module.PaymentResolutionWorker(
        poll_interval=10,
        batch_size=20,
        stale_wait_seconds=120
    )

    worker.process_once()

    d.resolution.get_pending_resolutions.assert_called_once_with(
        limit=20
    )

    d.stale_repository.get_stale_sent_payments.assert_called_once_with(
        wait_seconds=120,
        limit=20
    )

    d.payments.get_due_unknown_payments.assert_called_once_with(
        limit=20
    )


def test_stop_before_cycle(dependencies):

    d = dependencies

    d.worker.stop()

    result = d.worker.process_once()

    assert result == {
        "recovered": 0,
        "scheduled": 0,
        "queried": 0
    }

    d.resolution.get_pending_resolutions.assert_not_called()

    d.stale_repository.get_stale_sent_payments.assert_not_called()

    d.payments.get_due_unknown_payments.assert_not_called()


def test_stop_during_batch(dependencies):

    d = dependencies

    d.resolution.get_pending_resolutions.return_value = [
        {"payment_id": 123},
        {"payment_id": 124}
    ]

    def recover(_payment_id):

        d.worker.stop()

        return {"success": True}

    d.unknown.recover_confirmed_payment.side_effect = recover

    assert d.worker.recover_confirmed_payments() == 1

    d.unknown.recover_confirmed_payment.assert_called_once_with(
        123
    )


def test_run_forever_stops(dependencies):

    d = dependencies

    d.worker.process_once = MagicMock(
        side_effect=d.worker.stop
    )

    d.worker.run_forever()

    d.worker.process_once.assert_called_once()


@pytest.mark.parametrize(
    "batch_size",
    [0, -1, 201, True, 1.5]
)
def test_invalid_batch_size(batch_size):

    with pytest.raises(
        ValueError,
        match="Batch size"
    ):

        module.PaymentResolutionWorker(
            batch_size=batch_size
        )


@pytest.mark.parametrize(
    "wait_seconds",
    [0, 29, 86401, True, 60.5]
)
def test_invalid_wait(wait_seconds):

    with pytest.raises(
        ValueError,
        match="waiting period"
    ):

        module.PaymentResolutionWorker(
            stale_wait_seconds=wait_seconds
        )


@pytest.mark.parametrize(
    "poll_interval",
    [0, -1]
)
def test_invalid_poll_interval(poll_interval):

    with pytest.raises(
        ValueError,
        match="Poll interval"
    ):

        module.PaymentResolutionWorker(
            poll_interval=poll_interval
        )