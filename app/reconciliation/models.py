from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class PaymentRecord:
    payment_id: int
    reference: str
    amount: Decimal
    state: str


@dataclass(frozen=True)
class SettlementRecord:
    reference: str
    amount: Decimal
    status: str


@dataclass(frozen=True)
class ReconciliationItem:
    payment: PaymentRecord | None
    settlement: SettlementRecord | None
    result: str


@dataclass
class ReconciliationReport:
    biller_id: int
    report_date: date
    items: list[ReconciliationItem]

    @property
    def matched_count(self) -> int:
        return sum(
            1 for item in self.items
            if item.result == "MATCHED"
        )

    @property
    def discrepancy_count(self) -> int:
        return len(self.items) - self.matched_count