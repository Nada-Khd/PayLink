from decimal import Decimal

import pytest

from app.reconciliation.comparator import compare_payments
from app.reconciliation.models import (
    PaymentRecord,
    SettlementRecord,
)


@pytest.mark.parametrize(
    "state,status,expected",
    [
        ("REFUNDED", "FAILED", "MATCHED"),
        ("REFUNDED", "SUCCESS", "STATE_MISMATCH"),
        ("SENT_TO_BILLER", "SUCCESS", "STATE_MISMATCH"),
        ("SENT_TO_BILLER", "FAILED", "STATE_MISMATCH"),
        ("UNKNOWN", "SUCCESS", "STATE_MISMATCH"),
        ("UNKNOWN", "FAILED", "STATE_MISMATCH"),
        ("REJECTED", "SUCCESS", "STATE_MISMATCH"),
        ("REJECTED", "FAILED", "STATE_MISMATCH"),
        ("INITIATED", "SUCCESS", "STATE_MISMATCH"),
        ("FUNDS_HELD", "SUCCESS", "STATE_MISMATCH"),
    ],
)
def test_integrated_payment_states(state, status, expected):

    payment = PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state=state,
    )

    settlement = SettlementRecord(
        reference="PAY-001",
        amount=Decimal("350.00"),
        status=status,
    )

    items = compare_payments([payment], [settlement])

    assert len(items) == 1
    assert items[0].result == expected
    assert payment.state == state


def test_refunded_amount_mismatch():

    payment = PaymentRecord(
        payment_id=1,
        reference="PAY-001",
        amount=Decimal("350.00"),
        state="REFUNDED",
    )

    settlement = SettlementRecord(
        reference="PAY-001",
        amount=Decimal("300.00"),
        status="FAILED",
    )

    items = compare_payments([payment], [settlement])

    assert items[0].result == "AMOUNT_MISMATCH"


def test_refunded_hard_case_7():

    payment = PaymentRecord(
        payment_id=7,
        reference="PAY-007",
        amount=Decimal("350.00"),
        state="REFUNDED",
    )

    settlement = SettlementRecord(
        reference="PAY-007",
        amount=Decimal("350.00"),
        status="SUCCESS",
    )

    items = compare_payments([payment], [settlement])

    assert items[0].result == "STATE_MISMATCH"
    assert payment.state == "REFUNDED"