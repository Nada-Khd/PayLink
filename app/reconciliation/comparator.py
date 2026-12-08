from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationItem,
    SettlementRecord,
)


def compare_payments(
    payments: list[PaymentRecord],
    settlements: list[SettlementRecord],
) -> list[ReconciliationItem]:
    raise NotImplementedError