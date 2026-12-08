from datetime import date
from decimal import Decimal

import pytest

from app.reconciliation.models import PaymentRecord
from app.reconciliation.service import ReconciliationService


def test_generate_matching_report(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS\n",
        encoding="utf-8",
    )

    payments = [
        PaymentRecord(
            1, "PAY-001", Decimal("350.00"), "COMPLETED"
        ),
    ]

    service = ReconciliationService()

    report = service.generate_report(
        biller_id=1,
        report_date=date(2026, 12, 8),
        payments=payments,
        settlement_file=file,
    )

    assert report.biller_id == 1
    assert report.report_date == date(2026, 12, 8)
    assert report.matched_count == 1
    assert report.discrepancy_count == 0
    assert len(report.items) == 1
    assert report.items[0].result == "MATCHED"


def test_generate_report_with_discrepancies(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS\n"
        "PAY-002,200.00,SUCCESS\n"
        "PAY-003,100.00,SUCCESS\n"
        "PAY-005,250.00,SUCCESS\n",
        encoding="utf-8",
    )

    payments = [
        PaymentRecord(
            1, "PAY-001", Decimal("350.00"), "COMPLETED"
        ),
        PaymentRecord(
            2, "PAY-002", Decimal("200.00"), "FAILED"
        ),
        PaymentRecord(
            3, "PAY-003", Decimal("150.00"), "COMPLETED"
        ),
        PaymentRecord(
            4, "PAY-004", Decimal("500.00"), "COMPLETED"
        ),
    ]

    service = ReconciliationService()

    report = service.generate_report(
        1, date(2026, 12, 8), payments, file
    )

    assert len(report.items) == 5
    assert report.matched_count == 1
    assert report.discrepancy_count == 4

    assert {item.result for item in report.items} == {
        "MATCHED",
        "STATE_MISMATCH",
        "AMOUNT_MISMATCH",
        "MISSING_IN_PAYLINK",
        "MISSING_IN_BILLER",
    }


def test_generate_empty_report(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n",
        encoding="utf-8",
    )

    service = ReconciliationService()

    report = service.generate_report(
        1, date(2026, 12, 8), [], file
    )

    assert report.items == []
    assert report.matched_count == 0
    assert report.discrepancy_count == 0


def test_invalid_settlement_file(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,INVALID,SUCCESS\n",
        encoding="utf-8",
    )

    service = ReconciliationService()

    with pytest.raises(ValueError):
        service.generate_report(
            1, date(2026, 12, 8), [], file
        )


def test_missing_settlement_file(tmp_path):
    file = tmp_path / "missing.csv"

    service = ReconciliationService()

    with pytest.raises(FileNotFoundError):
        service.generate_report(
            1, date(2026, 12, 8), [], file
        )


def test_hard_case_7(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-007,350.00,SUCCESS\n",
        encoding="utf-8",
    )

    payment = PaymentRecord(
        7, "PAY-007", Decimal("350.00"), "FAILED"
    )

    service = ReconciliationService()

    report = service.generate_report(
        1, date(2026, 12, 8), [payment], file
    )

    assert report.matched_count == 0
    assert report.discrepancy_count == 1
    assert len(report.items) == 1

    item = report.items[0]

    assert item.result == "STATE_MISMATCH"
    assert item.payment == payment
    assert item.payment.state == "FAILED"
    assert item.settlement.reference == "PAY-007"
    assert item.settlement.status == "SUCCESS"

    assert payment.state == "FAILED"