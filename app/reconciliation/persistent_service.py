import logging
from datetime import date
from pathlib import Path

from app.payments.settlement_resolution import resolve_from_settlement
from app.reconciliation import reconciliation_repository
from app.reconciliation.comparator import compare_payments
from app.reconciliation.models import ReconciliationReport
from app.reconciliation.settlement import read_settlement_file

logger = logging.getLogger(__name__)


class PersistentReconciliationService:

    def process_settlement(
        self,
        biller_id: int,
        report_date: date,
        settlement_file: str | Path,
        *,
        authoritative: bool = False,
    ) -> dict:

        if (
            not isinstance(biller_id, int)
            or isinstance(biller_id, bool)
            or biller_id <= 0
        ):
            raise ValueError("Invalid biller ID.")

        existing = reconciliation_repository.get_report(
            biller_id,
            report_date,
        )

        if existing is not None:
            return {
                "success": True,
                "duplicate": True,
                "report": existing,
                "items": (
                    reconciliation_repository.get_report_items(
                        existing["id"]
                    )
                ),
            }

        settlements = read_settlement_file(settlement_file)

        payments = reconciliation_repository.get_biller_payments(
            biller_id,
            report_date,
        )

        settlements_by_reference = {
            settlement.reference: settlement
            for settlement in settlements
        }

        resolution_attempted = False

        for payment in payments:

            if payment.state != "UNKNOWN":
                continue

            settlement = settlements_by_reference.get(
                payment.reference
            )

            if settlement is None:
                if not authoritative:
                    continue

                resolution_amount = payment.amount
                resolution_status = "FAILED"

            else:
                if payment.amount != settlement.amount:
                    continue

                resolution_amount = settlement.amount
                resolution_status = settlement.status

            resolution_attempted = True

            try:
                result = resolve_from_settlement(
                    payment_id=payment.payment_id,
                    biller_id=biller_id,
                    reference=payment.reference,
                    amount=resolution_amount,
                    result=resolution_status,
                )

            except ValueError as error:
                if str(error) not in {
                    "Settlement conflicts with confirmed biller result.",
                    "Settlement conflicts with recorded callback.",
                }:
                    raise

                logger.warning(
                    "Settlement conflict for payment %s",
                    payment.payment_id,
                )
                continue

            except RuntimeError as error:
                if str(error) != (
                    "Settlement result conflicts with wallet hold."
                ):
                    raise

                logger.warning(
                    "Settlement wallet conflict for payment %s",
                    payment.payment_id,
                )
                continue

            if not result["success"]:
                raise RuntimeError(
                    "Settlement payment resolution failed."
                )

        if resolution_attempted:
            payments = reconciliation_repository.get_biller_payments(
                biller_id,
                report_date,
            )

        items = compare_payments(payments, settlements)

        report = ReconciliationReport(
            biller_id=biller_id,
            report_date=report_date,
            items=items,
        )

        result = reconciliation_repository.save_report(report)

        saved_report = result["report"]

        items = reconciliation_repository.get_report_items(
            saved_report["id"]
        )

        return {
            "success": result["success"],
            "duplicate": result["duplicate"],
            "report": saved_report,
            "items": items,
        }

    def retrieve_report(
        self,
        biller_id: int,
        report_date: date,
    ) -> dict | None:

        report = reconciliation_repository.get_report(
            biller_id,
            report_date,
        )

        if report is None:
            return None

        return {
            "report": report,
            "items": (
                reconciliation_repository.get_report_items(
                    report["id"]
                )
            ),
        }