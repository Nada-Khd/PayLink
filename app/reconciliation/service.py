from datetime import date
from pathlib import Path

from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationReport,
)


class ReconciliationService:
    def generate_report(
        self,
        biller_id: int,
        report_date: date,
        payments: list[PaymentRecord],
        settlement_file: str | Path,
    ) -> ReconciliationReport:
        raise NotImplementedError