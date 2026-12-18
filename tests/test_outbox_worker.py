from unittest.mock import Mock, patch

import pytest

from app.events.worker import OutboxWorker

TASK = {
    "id": 10,
    "payment_event_id": 20,
    "lock_token": "test-token",
    "attempt_count": 1,
}


@pytest.fixture
def dependencies():

    with (
        patch(
            "app.events.worker.expire_exhausted_tasks"
        ) as expire,
        patch(
            "app.events.worker.claim_next_task"
        ) as claim,
        patch(
            "app.events.worker.mark_processed"
        ) as processed,
        patch(
            "app.events.worker.mark_failed"
        ) as failed,
    ):
        expire.return_value = 0
        claim.return_value = TASK.copy()
        processed.return_value = True
        failed.return_value = True

        yield {
            "expire": expire,
            "claim": claim,
            "processed": processed,
            "failed": failed,
        }


def test_successful_processing(dependencies):

    handler = Mock()

    worker = OutboxWorker(
        "NOTIFICATIONS",
        handler,
    )

    assert worker.process_once() is True

    handler.assert_called_once_with(20)

    dependencies[
        "processed"
    ].assert_called_once_with(
        task_id=10,
        lock_token="test-token",
    )

    dependencies["failed"].assert_not_called()


def test_empty_queue(dependencies):

    dependencies["claim"].return_value = None

    handler = Mock()

    worker = OutboxWorker(
        "NOTIFICATIONS",
        handler,
    )

    assert worker.process_once() is False

    handler.assert_not_called()

    dependencies[
        "processed"
    ].assert_not_called()

    dependencies["failed"].assert_not_called()


def test_handler_failure(dependencies):

    handler = Mock(
        side_effect=RuntimeError(
            "Simulated failure."
        )
    )

    worker = OutboxWorker(
        "NOTIFICATIONS",
        handler,
    )

    assert worker.process_once() is True

    dependencies[
        "failed"
    ].assert_called_once_with(
        task_id=10,
        lock_token="test-token",
        error_message=(
            "Processing failed: RuntimeError"
        ),
        max_attempts=5,
    )

    dependencies[
        "processed"
    ].assert_not_called()


def test_exhausted_task_cleanup(dependencies):

    dependencies["expire"].return_value = 3

    worker = OutboxWorker(
        "NOTIFICATIONS",
        Mock(),
    )

    worker.process_once()

    dependencies[
        "expire"
    ].assert_called_once_with(
        consumer="NOTIFICATIONS",
        max_attempts=5,
    )


def test_custom_worker_configuration(dependencies):

    worker = OutboxWorker(
        consumer=" notifications ",
        handler=Mock(),
        lease_seconds=120,
        max_attempts=3,
        poll_interval=1,
    )

    worker.process_once()

    dependencies[
        "claim"
    ].assert_called_once_with(
        consumer="NOTIFICATIONS",
        lease_seconds=120,
        max_attempts=3,
    )

    dependencies[
        "expire"
    ].assert_called_once_with(
        consumer="NOTIFICATIONS",
        max_attempts=3,
    )


def test_lost_ownership_after_success(dependencies):

    dependencies[
        "processed"
    ].return_value = False

    worker = OutboxWorker(
        "NOTIFICATIONS",
        Mock(),
    )

    assert worker.process_once() is True

    dependencies["failed"].assert_not_called()


def test_lost_ownership_after_failure(dependencies):

    dependencies["failed"].return_value = False

    worker = OutboxWorker(
        "NOTIFICATIONS",
        Mock(side_effect=RuntimeError),
    )

    assert worker.process_once() is True

    dependencies[
        "processed"
    ].assert_not_called()


def test_database_claim_failure(dependencies):

    dependencies["claim"].side_effect = (
        RuntimeError("Database unavailable.")
    )

    handler = Mock()

    worker = OutboxWorker(
        "NOTIFICATIONS",
        handler,
    )

    with pytest.raises(RuntimeError):
        worker.process_once()

    handler.assert_not_called()


def test_completion_database_failure(dependencies):

    dependencies["processed"].side_effect = (
        RuntimeError("Database unavailable.")
    )

    worker = OutboxWorker(
        "NOTIFICATIONS",
        Mock(),
    )

    with pytest.raises(RuntimeError):
        worker.process_once()

    dependencies["failed"].assert_not_called()


def test_stop_worker():

    worker = OutboxWorker(
        "NOTIFICATIONS",
        Mock(),
    )

    assert not worker.stop_event.is_set()

    worker.stop()

    assert worker.stop_event.is_set()


def test_worker_loop_stops():

    worker = OutboxWorker(
        "NOTIFICATIONS",
        Mock(),
    )

    def process():
        worker.stop()
        return True

    with patch.object(
        worker,
        "process_once",
        side_effect=process,
    ) as process_once:

        worker.run_forever()

    process_once.assert_called_once()


def test_worker_loop_handles_database_error():

    worker = OutboxWorker(
        "NOTIFICATIONS",
        Mock(),
        poll_interval=0.01,
    )

    def process():
        worker.stop()
        raise RuntimeError("Database unavailable.")

    with patch.object(
        worker,
        "process_once",
        side_effect=process,
    ) as process_once:

        worker.run_forever()

    process_once.assert_called_once()


@pytest.mark.parametrize(
    "configuration",
    [
        {"consumer": ""},
        {"consumer": "A" * 51},
        {"lease_seconds": 0},
        {"lease_seconds": 3601},
        {"max_attempts": 0},
        {"poll_interval": 0},
        {"poll_interval": -1},
    ],
)
def test_invalid_configuration(configuration):

    arguments = {
        "consumer": "NOTIFICATIONS",
        "handler": Mock(),
    }

    arguments.update(configuration)

    with pytest.raises(ValueError):
        OutboxWorker(**arguments)