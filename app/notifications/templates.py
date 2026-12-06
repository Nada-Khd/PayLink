from decimal import Decimal


def payment_success_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
) -> str:
    return (
        f"Your payment of {amount:.2f} EGP "
        f"to {biller_name} was successful. "
        f"Reference: {payment_reference}."
    )