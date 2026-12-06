from decimal import Decimal

from app.notifications.templates import payment_success_message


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