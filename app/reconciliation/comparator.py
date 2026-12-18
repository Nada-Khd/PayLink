from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationItem,
    SettlementRecord,
)

STATE_MAPPING = {
    "COMPLETED": "SUCCESS",
    "FAILED": "FAILED",
    "REFUNDED": "FAILED",
}


def _compare_records(
    payment: PaymentRecord | None,
    settlement: SettlementRecord | None,
) -> ReconciliationItem:

    if payment is None:
        result = "MISSING_IN_PAYLINK"

    elif settlement is None:
        result = "MISSING_IN_BILLER"

    elif STATE_MAPPING.get(payment.state) != settlement.status:
        result = "STATE_MISMATCH"

    elif payment.amount != settlement.amount:
        result = "AMOUNT_MISMATCH"

    else:
        result = "MATCHED"

    return ReconciliationItem(
        payment=payment,
        settlement=settlement,
        result=result,
    )


def compare_payments(
    payments: list[PaymentRecord],
    settlements: list[SettlementRecord],
) -> list[ReconciliationItem]:

    payment_map = {
        payment.reference: payment
        for payment in payments
    }

    settlement_map = {
        settlement.reference: settlement
        for settlement in settlements
    }

    if len(payment_map) != len(payments):
        raise ValueError("Duplicate PayLink payment reference")

    if len(settlement_map) != len(settlements):
        raise ValueError("Duplicate settlement reference")

    references = payment_map.keys() | settlement_map.keys()

    items = []

    for reference in sorted(references):

        payment = payment_map.get(reference)
        settlement = settlement_map.get(reference)

        item = _compare_records(payment, settlement)

        items.append(item)

    return items