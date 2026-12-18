from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.reconciliation import persistent_service as module
from app.reconciliation.models import PaymentRecord

REPORT_DATE = date(2026, 12, 8)


def make_payment(state="UNKNOWN"):
    return PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state=state,
    )


@pytest.fixture
def dependencies(monkeypatch):
    repository = MagicMock()
    resolver = MagicMock()

    repository.get_report.return_value = None

    repository.get_biller_payments.return_value = [
        make_payment()
    ]

    repository.save_report.return_value = {
        "success": True,
        "duplicate": False,
        "report": {"id": 10},
    }

    repository.get_report_items.return_value = []

    resolver.return_value = {
        "success": True,
        "resolved": True,
    }

    monkeypatch.setattr(
        module,
        "reconciliation_repository",
        repository,
    )

    monkeypatch.setattr(
        module,
        "resolve_from_settlement",
        resolver,
    )

    return repository, resolver


@pytest.fixture
def settlement_file(tmp_path):
    return tmp_path / "settlement.csv"


def write_settlement(
    file,
    reference="PAY-001",
    amount="350.00",
    status="SUCCESS",
):
    file.write_text(
        "reference,amount,status\n"
        f"{reference},{amount},{status}\n",
        encoding="utf-8",
    )


def process(file):
    service = module.PersistentReconciliationService()

    return service.process_settlement(
        1,
        REPORT_DATE,
        file,
    )


@pytest.mark.parametrize(
    ("status", "final_state"),
    [
        ("SUCCESS", "COMPLETED"),
        ("FAILED", "REFUNDED"),
    ],
)
def test_resolve_unknown_payment(
    dependencies,
    settlement_file,
    status,
    final_state,
):
    repository, resolver = dependencies

    write_settlement(settlement_file, status=status)

    repository.get_biller_payments.side_effect = [
        [make_payment()],
        [make_payment(final_state)],
    ]

    result = process(settlement_file)

    assert result["success"]

    resolver.assert_called_once_with(
        payment_id=1,
        biller_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        result=status,
    )

    assert repository.get_biller_payments.call_count == 2

    report = repository.save_report.call_args.args[0]

    assert report.matched_count == 1
    assert report.discrepancy_count == 0
    assert report.items[0].result == "MATCHED"


def test_amount_mismatch(dependencies, settlement_file):
    repository, resolver = dependencies

    write_settlement(
        settlement_file,
        amount="500.00",
    )

    process(settlement_file)

    resolver.assert_not_called()

    report = repository.save_report.call_args.args[0]

    assert report.discrepancy_count == 1


def test_missing_entry(dependencies, settlement_file):
    repository, resolver = dependencies

    settlement_file.write_text(
        "reference,amount,status\n",
        encoding="utf-8",
    )

    process(settlement_file)

    resolver.assert_not_called()

    report = repository.save_report.call_args.args[0]

    assert report.items[0].result == "MISSING_IN_BILLER"


@pytest.mark.parametrize(
    "state",
    [
        "COMPLETED",
        "FAILED",
        "REFUNDED",
        "SENT_TO_BILLER",
    ],
)
def test_non_unknown_payment(
    dependencies,
    settlement_file,
    state,
):
    repository, resolver = dependencies

    repository.get_biller_payments.return_value = [
        make_payment(state)
    ]

    write_settlement(settlement_file)

    process(settlement_file)

    resolver.assert_not_called()

    repository.get_biller_payments.assert_called_once()

    report = repository.save_report.call_args.args[0]

    if state == "COMPLETED":
        assert report.matched_count == 1
    else:
        assert report.items[0].result == "STATE_MISMATCH"


def test_duplicate_report(dependencies, settlement_file):
    repository, resolver = dependencies

    repository.get_report.return_value = {"id": 10}

    result = process(settlement_file)

    assert result["duplicate"]

    resolver.assert_not_called()
    repository.get_biller_payments.assert_not_called()
    repository.save_report.assert_not_called()


def test_invalid_csv_prevents_resolution(
    dependencies,
    settlement_file,
):
    repository, resolver = dependencies

    settlement_file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS\n"
        "PAY-002,INVALID,SUCCESS\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        process(settlement_file)

    resolver.assert_not_called()
    repository.save_report.assert_not_called()


@pytest.mark.parametrize(
    "message",
    [
        "Settlement conflicts with confirmed biller result.",
        "Settlement conflicts with recorded callback.",
    ],
)
def test_conflicting_result(
    dependencies,
    settlement_file,
    message,
):
    repository, resolver = dependencies

    write_settlement(settlement_file)

    resolver.side_effect = ValueError(message)

    process(settlement_file)

    report = repository.save_report.call_args.args[0]

    assert report.items[0].result == "STATE_MISMATCH"


def test_conflicting_wallet_hold(
    dependencies,
    settlement_file,
):
    repository, resolver = dependencies

    write_settlement(settlement_file)

    resolver.side_effect = RuntimeError(
        "Settlement result conflicts with wallet hold."
    )

    process(settlement_file)

    report = repository.save_report.call_args.args[0]

    assert report.items[0].result == "STATE_MISMATCH"


def test_resolution_database_failure(
    dependencies,
    settlement_file,
):
    repository, resolver = dependencies

    write_settlement(settlement_file)

    resolver.side_effect = RuntimeError(
        "Database unavailable."
    )

    with pytest.raises(RuntimeError, match="Database unavailable"):
        process(settlement_file)

    repository.save_report.assert_not_called()


def test_unsuccessful_resolution(
    dependencies,
    settlement_file,
):
    repository, resolver = dependencies

    write_settlement(settlement_file)

    resolver.return_value = {
        "success": False,
        "resolved": False,
    }

    with pytest.raises(RuntimeError, match="resolution failed"):
        process(settlement_file)

    repository.save_report.assert_not_called()

def test_authoritative_missing_entry(
    dependencies,
    settlement_file,
):
    repository, resolver = dependencies

    settlement_file.write_text(
        "reference,amount,status\n",
        encoding="utf-8",
    )

    repository.get_biller_payments.side_effect = [
        [make_payment()],
        [make_payment("REFUNDED")],
    ]

    service = module.PersistentReconciliationService()

    result = service.process_settlement(
        1,
        REPORT_DATE,
        settlement_file,
        authoritative=True,
    )

    assert result["success"]

    resolver.assert_called_once_with(
        payment_id=1,
        biller_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        result="FAILED",
    )

    report = repository.save_report.call_args.args[0]

    assert report.items[0].payment.state == "REFUNDED"
    assert report.items[0].result == "MISSING_IN_BILLER"


def test_authoritative_missing_completed_payment(
    dependencies,
    settlement_file,
):
    repository, resolver = dependencies

    repository.get_biller_payments.return_value = [
        make_payment("COMPLETED")
    ]

    settlement_file.write_text(
        "reference,amount,status\n",
        encoding="utf-8",
    )

    service = module.PersistentReconciliationService()

    service.process_settlement(
        1,
        REPORT_DATE,
        settlement_file,
        authoritative=True,
    )

    resolver.assert_not_called()

    report = repository.save_report.call_args.args[0]

    assert report.items[0].result == "MISSING_IN_BILLER"
    assert report.items[0].payment.state == "COMPLETED"