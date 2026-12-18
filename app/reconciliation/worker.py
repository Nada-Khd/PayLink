import logging
import os
import re
import signal
from datetime import UTC, date, datetime
from math import isfinite
from pathlib import Path
from threading import Event

from sqlalchemy import text

from app.database import engine
from app.reconciliation import reconciliation_repository
from app.reconciliation.persistent_service import (
    PersistentReconciliationService,
)

logger = logging.getLogger(__name__)

FILE_PATTERN = re.compile(
    r"([A-Z0-9]+)_(\d{4}-\d{2}-\d{2})\.csv"
)


def parse_settlement_filename(filename: str):

    match = FILE_PATTERN.fullmatch(filename)

    if match is None:
        raise ValueError("Invalid settlement filename.")

    biller_code, date_value = match.groups()

    report_date = date.fromisoformat(date_value)

    return biller_code, report_date


def get_biller_id(biller_code: str):

    query = text("""
        SELECT id
        FROM dbo.billers
        WHERE code = :code
    """)

    with engine.connect() as connection:

        return connection.execute(
            query,
            {"code": biller_code},
        ).scalar_one_or_none()


class ReconciliationWorker:

    def __init__(
        self,
        settlement_directory: str | Path,
        poll_interval: float = 60,
    ):

        if (
            not isfinite(poll_interval)
            or poll_interval <= 0
        ):
            raise ValueError("Invalid polling interval.")

        self.settlement_directory = Path(
            settlement_directory
        )

        self.poll_interval = poll_interval

        self.service = PersistentReconciliationService()

        self.stop_event = Event()

    def stop(self):

        self.stop_event.set()

    def process_file(self, file_path: Path):

        biller_code, report_date = (
            parse_settlement_filename(file_path.name)
        )

        today = datetime.now(UTC).date()

        if report_date >= today:

            return "deferred"

        biller_id = get_biller_id(biller_code)

        if biller_id is None:

            raise ValueError("Unknown settlement biller.")

        existing = reconciliation_repository.get_report(
            biller_id,
            report_date,
        )

        if existing is not None:

            return "duplicate"

        result = self.service.process_settlement(
            biller_id=biller_id,
            report_date=report_date,
            settlement_file=file_path,
        )

        if not result.get("success"):

            raise RuntimeError(
                "Reconciliation report generation failed."
            )

        if result.get("duplicate"):

            return "duplicate"

        logger.info(
            "Reconciliation completed: "
            "biller=%s date=%s matched=%s discrepancies=%s",
            biller_code,
            report_date,
            result["report"]["matched_count"],
            result["report"]["discrepancy_count"],
        )

        return "processed"

    def process_once(self):

        counts = {
            "processed": 0,
            "duplicate": 0,
            "deferred": 0,
            "failed": 0,
        }

        if self.stop_event.is_set():

            return counts

        if not self.settlement_directory.is_dir():

            raise FileNotFoundError(
                "Settlement directory is unavailable."
            )

        files = sorted(
            self.settlement_directory.glob("*.csv")
        )

        for file_path in files:

            if self.stop_event.is_set():

                break

            if (
                not file_path.is_file()
                or file_path.is_symlink()
            ):

                continue

            try:

                status = self.process_file(file_path)

                counts[status] += 1

            except Exception as error:  # noqa: BLE001

                counts["failed"] += 1

                logger.error(
                    "Settlement processing failed: "
                    "file=%s error=%s",
                    file_path.name,
                    type(error).__name__,
                )

        return counts

    def run_forever(self):

        logger.info(
            "Reconciliation worker started."
        )

        while not self.stop_event.is_set():

            try:

                self.process_once()

            except Exception as error:  # noqa: BLE001

                logger.error(
                    "Reconciliation worker error: %s",
                    type(error).__name__,
                )

            self.stop_event.wait(
                self.poll_interval
            )

        logger.info(
            "Reconciliation worker stopped."
        )


def main():

    logging.basicConfig(level=logging.INFO)

    directory = os.getenv(
        "PAYLINK_SETTLEMENT_DIRECTORY",
        "settlements",
    )

    poll_interval = float(
        os.getenv(
            "PAYLINK_RECONCILIATION_POLL_INTERVAL",
            "60",
        )
    )

    worker = ReconciliationWorker(
        settlement_directory=directory,
        poll_interval=poll_interval,
    )

    def shutdown(_signum, _frame):

        worker.stop()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    worker.run_forever()


if __name__ == "__main__":

    main()