from decimal import Decimal


def payment_success_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
) -> str:
    raise NotImplementedError