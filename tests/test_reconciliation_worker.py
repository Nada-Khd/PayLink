from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app.reconciliation import worker as module


@pytest.fixture
def environment(tmp_path, monkeypatch):

    worker = module.ReconciliationWorker(
        settlement_directory=tmp_path,
        poll_interval=1,
    )

    biller_lookup = MagicMock(return_value=1)

    repository = MagicMock()
    repository.get_report.return_value = None

    service = MagicMock()

    service.process_settlement.return_value = {
        "success": True,
        "duplicate": False,
        "report": {
            "id": 1,
            "matched_count": 2,
            "discrepancy_count": 1,
        },
        "items": [],
    }

    monkeypatch.setattr(
        module,
        "get_biller_id",
        biller_lookup,
    )

    monkeypatch.setattr(
        module,
        "reconciliation_repository",
        repository,
    )

    worker.service = service

    return worker, biller_lookup, repository, service


def create_file(
    worker,
    biller="ELECTROCO",
    report_date=None,
):

    if report_date is None:

        report_date = (
            datetime.now(UTC).date()
            - timedelta(days=1)
        )

    path = worker.settlement_directory / (
        f"{biller}_{report_date.isoformat()}.csv"
    )

    path.write_text(
        "reference,amount,status\n"
        "TEST-001,100.00,SUCCESS\n",
        encoding="utf-8",
    )

    return path


# ==========================================
# FILENAME VALIDATION
# ==========================================


@pytest.mark.parametrize(
    "biller",
    ["ELECTROCO", "AQUACO", "TOPUPNET"],
)
def test_valid_filename(biller):

    result = module.parse_settlement_filename(
        f"{biller}_2026-12-10.csv"
    )

    assert result == (
        biller,
        date(2026, 12, 10),
    )


@pytest.mark.parametrize(
    "filename",
    [
        "invalid.csv",
        "electroco_2026-12-10.csv",
        "ELECTROCO_2026-13-10.csv",
        "ELECTROCO_2026-02-30.csv",
        "ELECTROCO_2026-12-10.txt",
        "ELECTROCO_12-10-2026.csv",
        "ELECTROCO_2026-12-10.csv.bak",
    ],
)
def test_invalid_filename(filename):

    with pytest.raises(ValueError):

        module.parse_settlement_filename(
            filename
        )


# ==========================================
# WORKER CONFIGURATION
# ==========================================


@pytest.mark.parametrize(
    "interval",
    [0, -1, float("inf"), float("nan")],
)
def test_invalid_poll_interval(
    tmp_path,
    interval,
):

    with pytest.raises(ValueError):

        module.ReconciliationWorker(
            settlement_directory=tmp_path,
            poll_interval=interval,
        )


def test_worker_initialization(tmp_path):

    worker = module.ReconciliationWorker(
        settlement_directory=tmp_path,
        poll_interval=30,
    )

    assert worker.settlement_directory == tmp_path
    assert worker.poll_interval == 30
    assert not worker.stop_event.is_set()


def test_stop_worker(environment):

    worker, _, _, _ = environment

    worker.stop()

    assert worker.stop_event.is_set()


# ==========================================
# SETTLEMENT PROCESSING
# ==========================================


def test_process_valid_file(environment):

    worker, lookup, repository, service = environment

    path = create_file(worker)

    result = worker.process_file(path)

    assert result == "processed"

    lookup.assert_called_once_with("ELECTROCO")

    _, report_date = module.parse_settlement_filename(
        path.name
    )

    repository.get_report.assert_called_once_with(
        1,
        report_date,
    )

    service.process_settlement.assert_called_once_with(
        biller_id=1,
        report_date=report_date,
        settlement_file=path,
    )


def test_existing_report_skipped(environment):

    worker, _, repository, service = environment

    repository.get_report.return_value = {
        "id": 10
    }

    path = create_file(worker)

    assert worker.process_file(path) == "duplicate"

    service.process_settlement.assert_not_called()


def test_concurrent_duplicate_report(environment):

    worker, _, _, service = environment

    service.process_settlement.return_value = {
        "success": True,
        "duplicate": True,
    }

    path = create_file(worker)

    assert worker.process_file(path) == "duplicate"


def test_unknown_biller(environment):

    worker, lookup, _, service = environment

    lookup.return_value = None

    path = create_file(
        worker,
        biller="UNKNOWN",
    )

    with pytest.raises(
        ValueError,
        match="Unknown settlement biller",
    ):

        worker.process_file(path)

    service.process_settlement.assert_not_called()


@pytest.mark.parametrize("days", [0, 1, 30])
def test_current_and_future_files_deferred(
    environment,
    days,
):

    worker, lookup, _, service = environment

    report_date = (
        datetime.now(UTC).date()
        + timedelta(days=days)
    )

    path = create_file(
        worker,
        report_date=report_date,
    )

    assert worker.process_file(path) == "deferred"

    lookup.assert_not_called()

    service.process_settlement.assert_not_called()


def test_late_settlement_processed(environment):

    worker, _, _, service = environment

    path = create_file(
        worker,
        report_date=date(2020, 1, 1),
    )

    assert worker.process_file(path) == "processed"

    service.process_settlement.assert_called_once()


def test_unsuccessful_service_result(environment):

    worker, _, _, service = environment

    service.process_settlement.return_value = {
        "success": False
    }

    path = create_file(worker)

    with pytest.raises(RuntimeError):

        worker.process_file(path)


# ==========================================
# DIRECTORY SCANNING
# ==========================================


def test_empty_directory(environment):

    worker, _, _, service = environment

    assert worker.process_once() == {
        "processed": 0,
        "duplicate": 0,
        "deferred": 0,
        "failed": 0,
    }

    service.process_settlement.assert_not_called()


def test_missing_directory(environment):

    worker, _, _, _ = environment

    worker.settlement_directory = (
        worker.settlement_directory / "missing"
    )

    with pytest.raises(FileNotFoundError):

        worker.process_once()


def test_non_csv_files_ignored(environment):

    worker, _, _, service = environment

    path = worker.settlement_directory / "notes.txt"

    path.write_text("Not a settlement")

    result = worker.process_once()

    assert result["processed"] == 0
    assert result["failed"] == 0

    service.process_settlement.assert_not_called()


def test_csv_directory_ignored(environment):

    worker, _, _, service = environment

    path = worker.settlement_directory / "folder.csv"

    path.mkdir()

    result = worker.process_once()

    assert result["processed"] == 0
    assert result["failed"] == 0

    service.process_settlement.assert_not_called()


def test_multiple_billers(environment):

    worker, _, _, service = environment

    for biller in [
        "ELECTROCO",
        "AQUACO",
        "TOPUPNET",
    ]:

        create_file(
            worker,
            biller=biller,
        )

    result = worker.process_once()

    assert result["processed"] == 3
    assert result["failed"] == 0

    assert service.process_settlement.call_count == 3


def test_invalid_filename_does_not_stop_batch(
    environment,
):

    worker, _, _, service = environment

    invalid = (
        worker.settlement_directory
        / "invalid.csv"
    )

    invalid.write_text("Invalid")

    create_file(worker)

    result = worker.process_once()

    assert result["processed"] == 1
    assert result["failed"] == 1

    service.process_settlement.assert_called_once()


def test_service_failure_does_not_stop_batch(
    environment,
):

    worker, _, _, service = environment

    create_file(worker, biller="AQUACO")
    create_file(worker, biller="ELECTROCO")

    successful_result = (
        service.process_settlement.return_value
    )

    service.process_settlement.side_effect = [
        ValueError("Invalid settlement"),
        successful_result,
    ]

    result = worker.process_once()

    assert result["processed"] == 1
    assert result["failed"] == 1


def test_failed_file_retried(environment):

    worker, _, _, service = environment

    create_file(worker)

    successful_result = (
        service.process_settlement.return_value
    )

    service.process_settlement.side_effect = [
        ValueError("Invalid settlement"),
        successful_result,
    ]

    first = worker.process_once()
    second = worker.process_once()

    assert first["failed"] == 1
    assert second["processed"] == 1

    assert service.process_settlement.call_count == 2


def test_duplicate_count(environment):

    worker, _, repository, service = environment

    repository.get_report.return_value = {
        "id": 10
    }

    create_file(worker)

    result = worker.process_once()

    assert result["duplicate"] == 1
    assert result["processed"] == 0

    service.process_settlement.assert_not_called()


def test_deferred_count(environment):

    worker, _, _, service = environment

    create_file(
        worker,
        report_date=datetime.now(UTC).date(),
    )

    result = worker.process_once()

    assert result["deferred"] == 1
    assert result["processed"] == 0

    service.process_settlement.assert_not_called()


def test_stopped_worker_does_not_process(
    environment,
):

    worker, _, _, service = environment

    create_file(worker)

    worker.stop()

    result = worker.process_once()

    assert result == {
        "processed": 0,
        "duplicate": 0,
        "deferred": 0,
        "failed": 0,
    }

    service.process_settlement.assert_not_called()


def test_stop_during_batch(environment):

    worker, _, _, service = environment

    create_file(worker, biller="AQUACO")
    create_file(worker, biller="ELECTROCO")

    successful_result = (
        service.process_settlement.return_value
    )

    def process_and_stop(**_kwargs):

        worker.stop()

        return successful_result

    service.process_settlement.side_effect = (
        process_and_stop
    )

    result = worker.process_once()

    assert result["processed"] == 1

    service.process_settlement.assert_called_once()


# ==========================================
# CONTINUOUS WORKER
# ==========================================


def test_run_forever_stops_cleanly(
    environment,
    monkeypatch,
):

    worker, _, _, _ = environment

    process = MagicMock(
        side_effect=worker.stop
    )

    monkeypatch.setattr(
        worker,
        "process_once",
        process,
    )

    worker.run_forever()

    process.assert_called_once()

    assert worker.stop_event.is_set()


def test_run_forever_recovers_from_error(
    environment,
    monkeypatch,
):

    worker, _, _, _ = environment

    process = MagicMock(
        side_effect=[
            RuntimeError("Temporary error"),
            None,
        ]
    )

    monkeypatch.setattr(
        worker,
        "process_once",
        process,
    )

    def wait(_interval):

        if process.call_count >= 2:

            worker.stop()

    monkeypatch.setattr(
        worker.stop_event,
        "wait",
        wait,
    )

    worker.run_forever()

    assert process.call_count == 2

    assert worker.stop_event.is_set()
