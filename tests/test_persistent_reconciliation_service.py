from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.reconciliation.models import PaymentRecord
from app.reconciliation.persistent_service import (
    PersistentReconciliationService,
)

REPOSITORY = (
    "app.reconciliation.persistent_service."
    "reconciliation_repository"
)

REPORT_DATE = date(2026, 12, 8)

PAYMENT = PaymentRecord(
    payment_id=1,
    reference="PAY-001",
    amount=Decimal("350.00"),
    state="COMPLETED",
)

SAVED_REPORT = {
    "id": 10,
    "biller_id": 1,
    "report_date": REPORT_DATE,
    "matched_count": 1,
    "discrepancy_count": 0,
}

SAVED_ITEMS = [
    {
        "id": 20,
        "report_id": 10,
        "payment_id": 1,
        "result": "MATCHED",
    },
]


@pytest.fixture
def settlement_file(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS\n",
        encoding="utf-8",
    )

    return file


@pytest.fixture
def repository():
    with patch(REPOSITORY) as mock:
        mock.get_report.return_value = None

        mock.get_biller_payments.return_value = [
            PAYMENT
        ]

        mock.save_report.return_value = {
            "success": True,
            "duplicate": False,
            "report": SAVED_REPORT,
        }

        mock.get_report_items.return_value = SAVED_ITEMS

        yield mock


def test_process_settlement(repository, settlement_file):

    service = PersistentReconciliationService()

    result = service.process_settlement(
        1,
        REPORT_DATE,
        settlement_file,
    )

    assert result["success"]
    assert not result["duplicate"]
    assert result["report"] == SAVED_REPORT
    assert result["items"] == SAVED_ITEMS

    repository.get_biller_payments.assert_called_once_with(
        1,
        REPORT_DATE,
    )

    repository.save_report.assert_called_once()

    report = repository.save_report.call_args.args[0]

    assert report.matched_count == 1
    assert report.discrepancy_count == 0
    assert report.items[0].result == "MATCHED"


def test_duplicate_report(repository, settlement_file):

    repository.get_report.return_value = SAVED_REPORT

    service = PersistentReconciliationService()

    result = service.process_settlement(
        1,
        REPORT_DATE,
        settlement_file,
    )

    assert result["success"]
    assert result["duplicate"]
    assert result["report"] == SAVED_REPORT

    repository.get_biller_payments.assert_not_called()
    repository.save_report.assert_not_called()


def test_state_mismatch(repository, tmp_path):

    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,FAILED\n",
        encoding="utf-8",
    )

    service = PersistentReconciliationService()

    service.process_settlement(
        1,
        REPORT_DATE,
        file,
    )

    report = repository.save_report.call_args.args[0]

    assert report.matched_count == 0
    assert report.discrepancy_count == 1
    assert report.items[0].result == "STATE_MISMATCH"


def test_hard_case_7(repository, settlement_file):

    failed_payment = PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state="FAILED",
    )

    repository.get_biller_payments.return_value = [
        failed_payment
    ]

    service = PersistentReconciliationService()

    service.process_settlement(
        1,
        REPORT_DATE,
        settlement_file,
    )

    report = repository.save_report.call_args.args[0]

    assert report.discrepancy_count == 1
    assert report.items[0].result == "STATE_MISMATCH"
    assert failed_payment.state == "FAILED"


def test_refunded_hard_case_7(
    repository,
    settlement_file,
):

    refunded_payment = PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state="REFUNDED",
    )

    repository.get_biller_payments.return_value = [
        refunded_payment
    ]

    service = PersistentReconciliationService()

    service.process_settlement(
        1,
        REPORT_DATE,
        settlement_file,
    )

    report = repository.save_report.call_args.args[0]

    assert report.discrepancy_count == 1
    assert report.items[0].result == "STATE_MISMATCH"
    assert refunded_payment.state == "REFUNDED"


def test_invalid_settlement(repository, tmp_path):

    file = tmp_path / "invalid.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,INVALID,SUCCESS\n",
        encoding="utf-8",
    )

    service = PersistentReconciliationService()

    with pytest.raises(ValueError):
        service.process_settlement(
            1,
            REPORT_DATE,
            file,
        )

    repository.save_report.assert_not_called()


def test_missing_settlement(repository, tmp_path):

    service = PersistentReconciliationService()

    with pytest.raises(FileNotFoundError):
        service.process_settlement(
            1,
            REPORT_DATE,
            tmp_path / "missing.csv",
        )

    repository.save_report.assert_not_called()


@pytest.mark.parametrize(
    "biller_id",
    [0, -1, True, "1", None],
)
def test_invalid_biller_id(
    repository,
    settlement_file,
    biller_id,
):

    service = PersistentReconciliationService()

    with pytest.raises(ValueError):
        service.process_settlement(
            biller_id,
            REPORT_DATE,
            settlement_file,
        )

    repository.get_report.assert_not_called()
    repository.save_report.assert_not_called()


def test_database_failure(repository, settlement_file):

    repository.save_report.side_effect = RuntimeError(
        "Database unavailable."
    )

    service = PersistentReconciliationService()

    with pytest.raises(RuntimeError):
        service.process_settlement(
            1,
            REPORT_DATE,
            settlement_file,
        )

    repository.get_report_items.assert_not_called()


def test_concurrent_duplicate_result(
    repository,
    settlement_file,
):

    repository.save_report.return_value = {
        "success": True,
        "duplicate": True,
        "report": SAVED_REPORT,
    }

    service = PersistentReconciliationService()

    result = service.process_settlement(
        1,
        REPORT_DATE,
        settlement_file,
    )

    assert result["success"]
    assert result["duplicate"]
    assert result["report"] == SAVED_REPORT
    assert result["items"] == SAVED_ITEMS


def test_retrieve_existing_report(repository):

    repository.get_report.return_value = SAVED_REPORT

    service = PersistentReconciliationService()

    result = service.retrieve_report(
        1,
        REPORT_DATE,
    )

    assert result["report"] == SAVED_REPORT
    assert result["items"] == SAVED_ITEMS

    repository.get_report_items.assert_called_once_with(
        10
    )


def test_retrieve_missing_report(repository):

    service = PersistentReconciliationService()

    result = service.retrieve_report(
        1,
        REPORT_DATE,
    )

    assert result is None

    repository.get_report_items.assert_not_called()