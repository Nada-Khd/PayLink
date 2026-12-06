from decimal import Decimal


def payment_success_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
) -> str:
    """Generate a customer notification for a successful payment."""
    return (
        f"Your payment of {amount:.2f} EGP "
        f"to {biller_name} was successful. "
        f"Reference: {payment_reference}."
    )


def payment_failure_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
    failure_reason: str,
) -> str:
    return (
        f"Your payment of {amount:.2f} EGP "
        f"to {biller_name} was unsuccessful. "
        f"Reason: {failure_reason}. "
        f"Reference: {payment_reference}."
    )