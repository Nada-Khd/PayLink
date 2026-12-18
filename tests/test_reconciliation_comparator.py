from decimal import Decimal

import pytest

from app.reconciliation.comparator import compare_payments
from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationItem,
    SettlementRecord,
)


@pytest.mark.parametrize(
    "state,status",
    [
        ("COMPLETED", "SUCCESS"),
        ("FAILED", "FAILED"),
    ],
)
def test_matching_payment(state, status):
    payment = PaymentRecord(
        1, "PAY-001", Decimal("350.00"), state
    )

    settlement = SettlementRecord(
        "PAY-001", Decimal("350.00"), status
    )

    assert compare_payments([payment], [settlement]) == [
        ReconciliationItem(payment, settlement, "MATCHED")
    ]


@pytest.mark.parametrize(
    "state,status",
    [
        ("FAILED", "SUCCESS"),
        ("COMPLETED", "FAILED"),
        ("UNKNOWN", "SUCCESS"),
        ("UNKNOWN", "FAILED"),
    ],
)
def test_state_mismatch(state, status):
    payment = PaymentRecord(
        1, "PAY-001", Decimal("350.00"), state
    )

    settlement = SettlementRecord(
        "PAY-001", Decimal("350.00"), status
    )

    assert compare_payments([payment], [settlement]) == [
        ReconciliationItem(
            payment, settlement, "STATE_MISMATCH"
        )
    ]


def test_amount_mismatch():
    payment = PaymentRecord(
        1, "PAY-001", Decimal("350.00"), "COMPLETED"
    )

    settlement = SettlementRecord(
        "PAY-001", Decimal("300.00"), "SUCCESS"
    )

    assert compare_payments([payment], [settlement]) == [
        ReconciliationItem(
            payment, settlement, "AMOUNT_MISMATCH"
        )
    ]


def test_state_and_amount_mismatch():
    payment = PaymentRecord(
        1, "PAY-001", Decimal("350.00"), "FAILED"
    )

    settlement = SettlementRecord(
        "PAY-001", Decimal("300.00"), "SUCCESS"
    )

    assert compare_payments([payment], [settlement]) == [
        ReconciliationItem(
            payment, settlement, "STATE_MISMATCH"
        )
    ]


def test_missing_in_paylink():
    settlement = SettlementRecord(
        "PAY-001", Decimal("350.00"), "SUCCESS"
    )

    assert compare_payments([], [settlement]) == [
        ReconciliationItem(
            None, settlement, "MISSING_IN_PAYLINK"
        )
    ]


def test_missing_in_biller():
    payment = PaymentRecord(
        1, "PAY-001", Decimal("350.00"), "COMPLETED"
    )

    assert compare_payments([payment], []) == [
        ReconciliationItem(
            payment, None, "MISSING_IN_BILLER"
        )
    ]


def test_empty_inputs():
    assert compare_payments([], []) == []


def test_duplicate_payment_reference():
    payment = PaymentRecord(
        1, "PAY-001", Decimal("350.00"), "COMPLETED"
    )

    with pytest.raises(ValueError):
        compare_payments([payment, payment], [])


def test_duplicate_settlement_reference():
    settlement = SettlementRecord(
        "PAY-001", Decimal("350.00"), "SUCCESS"
    )

    with pytest.raises(ValueError):
        compare_payments([], [settlement, settlement])


def test_multiple_payments():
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

    settlements = [
        SettlementRecord(
            "PAY-005", Decimal("250.00"), "SUCCESS"
        ),
        SettlementRecord(
            "PAY-003", Decimal("100.00"), "SUCCESS"
        ),
        SettlementRecord(
            "PAY-001", Decimal("350.00"), "SUCCESS"
        ),
        SettlementRecord(
            "PAY-002", Decimal("200.00"), "SUCCESS"
        ),
    ]

    items = compare_payments(payments, settlements)

    assert len(items) == 5

    results = {
        item.payment.reference
        if item.payment is not None
        else item.settlement.reference: item.result
        for item in items
    }

    assert results == {
        "PAY-001": "MATCHED",
        "PAY-002": "STATE_MISMATCH",
        "PAY-003": "AMOUNT_MISMATCH",
        "PAY-004": "MISSING_IN_BILLER",
        "PAY-005": "MISSING_IN_PAYLINK",
    }