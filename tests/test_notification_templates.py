from decimal import Decimal

from app.notifications.templates import (
    payment_failure_message,
    payment_rejection_message,
    payment_success_message,
)


def test_payment_success_message():
    message = payment_success_message(
        payment_reference="PAY-001",
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
    )

    assert message == (
        "Your payment of 350.00 EGP to ElectroCo "
        "was successful. Reference: PAY-001."
    )

def test_payment_failure_message():
    message = payment_failure_message(
        payment_reference="PAY-002",
        biller_name="AquaCo",
        amount=Decimal("200.00"),
        failure_reason="Invalid customer account number",
    )

    assert message == (
        "Your payment of 200.00 EGP to AquaCo was unsuccessful. "
        "Reason: Invalid customer account number. "
        "Reference: PAY-002."
    )

def test_payment_rejection_message():
    message = payment_rejection_message(
        payment_reference="PAY-003",
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        rejection_reason="Daily payment limit exceeded",
    )

    assert message == (
        "Your payment of 350.00 EGP to ElectroCo was rejected. "
        "Reason: Daily payment limit exceeded. "
        "Reference: PAY-003."
    )
