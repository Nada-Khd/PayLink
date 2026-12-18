from datetime import date
from pathlib import Path

from app.reconciliation.comparator import compare_payments
from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationReport,
)
from app.reconciliation.settlement import read_settlement_file


class ReconciliationService:
    def generate_report(
        self,
        biller_id: int,
        report_date: date,
        payments: list[PaymentRecord],
        settlement_file: str | Path,
    ) -> ReconciliationReport:
        settlements = read_settlement_file(settlement_file)

        items = compare_payments(payments, settlements)

        return ReconciliationReport(
            biller_id=biller_id,
            report_date=report_date,
            items=items,
        )