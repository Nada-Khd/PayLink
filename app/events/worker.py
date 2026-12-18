import logging
import signal
from collections.abc import Callable
from threading import Event

from app.events.outbox_repository import (
    claim_next_task,
    expire_exhausted_tasks,
    mark_failed,
    mark_processed,
)

logger = logging.getLogger(__name__)


class OutboxWorker:

    def __init__(
        self,
        consumer: str,
        handler: Callable[[int], None],
        lease_seconds: int = 60,
        max_attempts: int = 5,
        poll_interval: float = 2.0,
    ):
        consumer = consumer.strip().upper()

        if not consumer or len(consumer) > 50:
            raise ValueError("Invalid consumer.")

        if not 1 <= lease_seconds <= 3600:
            raise ValueError("Invalid lease duration.")

        if max_attempts < 1:
            raise ValueError("Invalid maximum attempts.")

        if poll_interval <= 0:
            raise ValueError("Invalid polling interval.")

        self.consumer = consumer
        self.handler = handler
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.poll_interval = poll_interval
        self.stop_event = Event()

    def process_once(self) -> bool:

        expired_count = expire_exhausted_tasks(
            consumer=self.consumer,
            max_attempts=self.max_attempts,
        )

        if expired_count:
            logger.warning(
                "Moved %s exhausted tasks to DEAD_LETTER.",
                expired_count,
            )

        task = claim_next_task(
            consumer=self.consumer,
            lease_seconds=self.lease_seconds,
            max_attempts=self.max_attempts,
        )

        if task is None:
            return False

        task_id = task["id"]
        event_id = task["payment_event_id"]
        lock_token = str(task["lock_token"])

        try:
            self.handler(event_id)

        except Exception as error:  # noqa: BLE001
            logger.error(
                "Outbox task %s failed: %s",
                task_id,
                type(error).__name__,
            )

            updated = mark_failed(
                task_id=task_id,
                lock_token=lock_token,
                error_message=(
                    f"Processing failed: "
                    f"{type(error).__name__}"
                ),
                max_attempts=self.max_attempts,
            )

            if not updated:
                logger.warning(
                    "Ownership lost for failed task %s.",
                    task_id,
                )

            return True

        updated = mark_processed(
            task_id=task_id,
            lock_token=lock_token,
        )

        if updated:
            logger.info(
                "Outbox task %s processed successfully.",
                task_id,
            )

        else:
            logger.warning(
                "Ownership lost for completed task %s.",
                task_id,
            )

        return True

    def stop(self) -> None:
        self.stop_event.set()

    def run_forever(self) -> None:

        logger.info(
            "Outbox worker started for %s.",
            self.consumer,
        )

        while not self.stop_event.is_set():

            try:
                processed = self.process_once()

            except Exception as error:  # noqa: BLE001
                logger.error(
                    "Outbox worker error: %s",
                    type(error).__name__,
                )

                processed = False

            if not processed:
                self.stop_event.wait(
                    self.poll_interval
                )

        logger.info(
            "Outbox worker stopped for %s.",
            self.consumer,
        )


def run_worker(worker: OutboxWorker) -> None:

    def shutdown(_signum, _frame):
        worker.stop()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    worker.run_forever()