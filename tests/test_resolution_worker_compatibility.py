from unittest.mock import MagicMock

import pytest

from app.payments import resolution_worker as module


@pytest.fixture
def dependencies(monkeypatch):

    repository = MagicMock()
    resolver = MagicMock()

    resolver.resolve_unknown_payment.return_value = {
        "success": True,
        "resolved": True
    }

    monkeypatch.setattr(
        module,
        "payment_repository",
        repository
    )

    monkeypatch.setattr(
        module,
        "unknown_resolution",
        resolver
    )

    return repository, resolver


def test_due_payment_with_id(dependencies):

    repository, resolver = dependencies

    repository.get_due_unknown_payments.return_value = [
        {"id": 123}
    ]

    worker = module.PaymentResolutionWorker()

    assert worker.resolve_due_payments() == 1

    resolver.resolve_unknown_payment.assert_called_once_with(
        123
    )


def test_due_payment_with_payment_id(dependencies):

    repository, resolver = dependencies

    repository.get_due_unknown_payments.return_value = [
        {"payment_id": 123}
    ]

    worker = module.PaymentResolutionWorker()

    assert worker.resolve_due_payments() == 1

    resolver.resolve_unknown_payment.assert_called_once_with(
        123
    )


def test_mixed_identifier_formats(dependencies):

    repository, resolver = dependencies

    repository.get_due_unknown_payments.return_value = [
        {"id": 123},
        {"payment_id": 124}
    ]

    worker = module.PaymentResolutionWorker()

    assert worker.resolve_due_payments() == 2

    assert resolver.resolve_unknown_payment.call_count == 2


def test_missing_identifier_does_not_stop_batch(
    dependencies
):

    repository, resolver = dependencies

    repository.get_due_unknown_payments.return_value = [
        {"reference": "INVALID"},
        {"id": 124}
    ]

    worker = module.PaymentResolutionWorker()

    assert worker.resolve_due_payments() == 1

    resolver.resolve_unknown_payment.assert_called_once_with(
        124
    )


def test_null_payment_id_falls_back_to_id(
    dependencies
):

    repository, resolver = dependencies

    repository.get_due_unknown_payments.return_value = [
        {
            "payment_id": None,
            "id": 123
        }
    ]

    worker = module.PaymentResolutionWorker()

    assert worker.resolve_due_payments() == 1

    resolver.resolve_unknown_payment.assert_called_once_with(
        123
    )