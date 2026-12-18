import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text

from app.database import engine
from app.reconciliation import reconciliation_repository
from app.reconciliation.worker import (
    ReconciliationWorker,
    get_biller_id,
)

passed = []
failed = []
created_reports = []

biller_id = get_biller_id("ELECTROCO")

assert biller_id is not None


def find_unused_date():

    with engine.connect() as connection:

        for days in range(3650, 7300):

            candidate = (
                datetime.now(UTC).date()
                - timedelta(days=days)
            )

            count = connection.execute(
                text("""
                    SELECT COUNT(*)
                    FROM dbo.payments AS p
                    INNER JOIN dbo.biller_services AS s
                        ON s.id = p.service_id
                    WHERE s.biller_id = :biller_id
                      AND p.created_at >= :start_date
                      AND p.created_at < :end_date
                """),
                {
                    "biller_id": biller_id,
                    "start_date": candidate,
                    "end_date": candidate + timedelta(days=1),
                },
            ).scalar_one()

            existing = (
                reconciliation_repository.get_report(
                    biller_id,
                    candidate,
                )
            )

            if count == 0 and existing is None:

                return candidate

    raise RuntimeError("No unused test date found.")


def prepare_file(directory, report_date, content):

    path = directory / (
        f"ELECTROCO_{report_date.isoformat()}.csv"
    )

    path.write_text(
        content,
        encoding="utf-8",
    )

    return path


def valid_content():

    return (
        "reference,amount,status\n"
        f"TEST-{uuid4().hex},100.00,SUCCESS\n"
    )


def verify_report(report_date):

    report = reconciliation_repository.get_report(
        biller_id,
        report_date,
    )

    assert report is not None

    created_reports.append(report["id"])

    assert report["matched_count"] == 0
    assert report["discrepancy_count"] == 1

    items = reconciliation_repository.get_report_items(
        report["id"]
    )

    assert len(items) == 1

    assert items[0]["result"] == "MISSING_IN_PAYLINK"

    return report


def test_valid_settlement():

    report_date = find_unused_date()

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        prepare_file(
            directory,
            report_date,
            valid_content(),
        )

        worker = ReconciliationWorker(directory)

        result = worker.process_once()

        assert result["processed"] == 1
        assert result["failed"] == 0

        verify_report(report_date)


def test_duplicate_settlement():

    report_date = find_unused_date()

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        prepare_file(
            directory,
            report_date,
            valid_content(),
        )

        worker = ReconciliationWorker(directory)

        first = worker.process_once()

        assert first["processed"] == 1

        report = verify_report(report_date)

        second = worker.process_once()

        assert second["duplicate"] == 1
        assert second["processed"] == 0

        existing = reconciliation_repository.get_report(
            biller_id,
            report_date,
        )

        assert existing["id"] == report["id"]

        items = (
            reconciliation_repository.get_report_items(
                report["id"]
            )
        )

        assert len(items) == 1


def test_invalid_settlement():

    report_date = find_unused_date()

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        prepare_file(
            directory,
            report_date,
            "reference,amount,status\n"
            "TEST-INVALID,-100.00,SUCCESS\n",
        )

        worker = ReconciliationWorker(directory)

        result = worker.process_once()

        assert result["failed"] == 1
        assert result["processed"] == 0

        assert (
            reconciliation_repository.get_report(
                biller_id,
                report_date,
            )
            is None
        )


def test_corrected_settlement():

    report_date = find_unused_date()

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        path = prepare_file(
            directory,
            report_date,
            "invalid,data\n",
        )

        worker = ReconciliationWorker(directory)

        first = worker.process_once()

        assert first["failed"] == 1

        assert (
            reconciliation_repository.get_report(
                biller_id,
                report_date,
            )
            is None
        )

        path.write_text(
            valid_content(),
            encoding="utf-8",
        )

        second = worker.process_once()

        assert second["processed"] == 1
        assert second["failed"] == 0

        verify_report(report_date)


def test_unknown_biller():

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        report_date = find_unused_date()

        path = directory / (
            f"UNKNOWNTEST_{report_date.isoformat()}.csv"
        )

        path.write_text(
            valid_content(),
            encoding="utf-8",
        )

        worker = ReconciliationWorker(directory)

        result = worker.process_once()

        assert result["failed"] == 1
        assert result["processed"] == 0


def test_future_settlement():

    report_date = (
        datetime.now(UTC).date()
        + timedelta(days=1)
    )

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        prepare_file(
            directory,
            report_date,
            valid_content(),
        )

        worker = ReconciliationWorker(directory)

        result = worker.process_once()

        assert result["deferred"] == 1
        assert result["processed"] == 0
        assert result["failed"] == 0


def test_concurrent_workers():

    report_date = find_unused_date()

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        prepare_file(
            directory,
            report_date,
            valid_content(),
        )

        def run_worker():

            worker = ReconciliationWorker(directory)

            return worker.process_once()

        with ThreadPoolExecutor(
            max_workers=5
        ) as executor:

            futures = [
                executor.submit(run_worker)
                for _ in range(5)
            ]

            results = [
                future.result(timeout=60)
                for future in futures
            ]

        assert sum(
            result["processed"]
            for result in results
        ) == 1

        assert sum(
            result["duplicate"]
            for result in results
        ) == 4

        assert sum(
            result["failed"]
            for result in results
        ) == 0

        report = verify_report(report_date)

        with engine.connect() as connection:

            count = connection.execute(
                text("""
                    SELECT COUNT(*)
                    FROM dbo.reconciliation_reports
                    WHERE biller_id = :biller_id
                      AND report_date = :report_date
                """),
                {
                    "biller_id": biller_id,
                    "report_date": report_date,
                },
            ).scalar_one()

        assert count == 1

        items = (
            reconciliation_repository.get_report_items(
                report["id"]
            )
        )

        assert len(items) == 1


def test_report_survives_worker_restart():

    report_date = find_unused_date()

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        prepare_file(
            directory,
            report_date,
            valid_content(),
        )

        first_worker = ReconciliationWorker(directory)

        result = first_worker.process_once()

        assert result["processed"] == 1

        report = verify_report(report_date)

        first_worker.stop()

        second_worker = ReconciliationWorker(directory)

        result = second_worker.process_once()

        assert result["duplicate"] == 1

        existing = reconciliation_repository.get_report(
            biller_id,
            report_date,
        )

        assert existing["id"] == report["id"]


tests = [
    ("Valid settlement creates report", test_valid_settlement),
    ("Duplicate settlement skipped", test_duplicate_settlement),
    ("Invalid settlement rejected", test_invalid_settlement),
    ("Corrected settlement retried", test_corrected_settlement),
    ("Unknown biller rejected", test_unknown_biller),
    ("Future settlement deferred", test_future_settlement),
    ("Five concurrent workers", test_concurrent_workers),
    ("Report survives worker recreation", test_report_survives_worker_restart),
]


for name, function in tests:

    print(f"\n========== {name} ==========")

    try:

        function()

        passed.append(name)

        print("PASS:", name)

    except Exception:  # noqa: BLE001

        failed.append(name)

        print("FAIL:", name)

        traceback.print_exc()


print("\n========== CREATED REPORT IDS ==========")

print(created_reports)

print("\n========== FINAL RESULTS ==========")

print("Total:", len(tests))
print("Passed:", len(passed))
print("Failed:", len(failed))

if failed:

    for name in failed:

        print("FAILED:", name)

    raise SystemExit(1)

print("\nALL RECONCILIATION WORKER TESTS PASSED!")