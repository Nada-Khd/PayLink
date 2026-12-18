from datetime import date
from decimal import Decimal

from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationItem,
    ReconciliationReport,
    SettlementRecord,
)


def test_payment_record():
    payment = PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state="COMPLETED",
    )

    assert payment.payment_id == 1
    assert payment.reference == "PAY-001"
    assert payment.amount == Decimal("350.00")
    assert payment.state == "COMPLETED"


def test_settlement_record():
    settlement = SettlementRecord(
        reference="PAY-001",
        amount=Decimal("350.00"),
        status="SUCCESS",
    )

    assert settlement.reference == "PAY-001"
    assert settlement.amount == Decimal("350.00")
    assert settlement.status == "SUCCESS"


def test_matched_reconciliation_item():
    payment = PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state="COMPLETED",
    )

    settlement = SettlementRecord(
        reference="PAY-001",
        amount=Decimal("350.00"),
        status="SUCCESS",
    )

    item = ReconciliationItem(
        payment=payment,
        settlement=settlement,
        result="MATCHED",
    )

    assert item.payment == payment
    assert item.settlement == settlement
    assert item.result == "MATCHED"


def test_missing_in_paylink_item():
    settlement = SettlementRecord(
        reference="PAY-002",
        amount=Decimal("200.00"),
        status="SUCCESS",
    )

    item = ReconciliationItem(
        payment=None,
        settlement=settlement,
        result="MISSING_IN_PAYLINK",
    )

    assert item.payment is None
    assert item.settlement == settlement
    assert item.result == "MISSING_IN_PAYLINK"


def test_missing_in_biller_item():
    payment = PaymentRecord(
        payment_id=3,
        reference="PAY-003",
        amount=Decimal("150.00"),
        state="COMPLETED",
    )

    item = ReconciliationItem(
        payment=payment,
        settlement=None,
        result="MISSING_IN_BILLER",
    )

    assert item.payment == payment
    assert item.settlement is None
    assert item.result == "MISSING_IN_BILLER"


def test_reconciliation_report():
    payment = PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state="COMPLETED",
    )

    settlement = SettlementRecord(
        reference="PAY-001",
        amount=Decimal("350.00"),
        status="SUCCESS",
    )

    matched_item = ReconciliationItem(
        payment=payment,
        settlement=settlement,
        result="MATCHED",
    )

    missing_item = ReconciliationItem(
        payment=payment,
        settlement=None,
        result="MISSING_IN_BILLER",
    )

    report = ReconciliationReport(
        biller_id=1,
        report_date=date(2026, 12, 8),
        items=[matched_item, missing_item],
    )

    assert report.biller_id == 1
    assert report.report_date == date(2026, 12, 8)
    assert len(report.items) == 2
    assert report.matched_count == 1
    assert report.discrepancy_count == 1


def test_empty_reconciliation_report():
    report = ReconciliationReport(
        biller_id=1,
        report_date=date(2026, 12, 8),
        items=[],
    )

    assert report.matched_count == 0
    assert report.discrepancy_count == 0