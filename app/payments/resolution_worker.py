import logging
import signal
from threading import Event

from app.payments import (
    payment_repository,
    resolution_repository,
    stale_payment_recovery,
    stale_payment_repository,
    unknown_resolution,
)

logger = logging.getLogger(__name__)


class PaymentResolutionWorker:

    def __init__(
        self,
        poll_interval=5,
        batch_size=50,
        stale_wait_seconds=60
    ):

        if poll_interval <= 0:
            raise ValueError(
                "Poll interval must be positive."
            )

        if (
            not isinstance(batch_size, int)
            or isinstance(batch_size, bool)
            or not 1 <= batch_size <= 200
        ):
            raise ValueError(
                "Batch size must be between 1 and 200."
            )

        if (
            not isinstance(stale_wait_seconds, int)
            or isinstance(stale_wait_seconds, bool)
            or not 30 <= stale_wait_seconds <= 86400
        ):
            raise ValueError(
                "Invalid stale payment waiting period."
            )

        self.poll_interval = poll_interval
        self.batch_size = batch_size
        self.stale_wait_seconds = stale_wait_seconds

        self.stop_event = Event()

    def stop(self):

        self.stop_event.set()

    def _process_batch(
        self,
        loader,
        handler,
        task_name
    ):

        processed = 0

        if self.stop_event.is_set():
            return processed

        try:

            payments = loader()

        except Exception:

            logger.exception(
                "Could not load %s payments.",
                task_name
            )

            return processed

        for payment in payments:

            if self.stop_event.is_set():
                break

            payment_id = None

            try:

                payment_id = payment.get("payment_id")

                if payment_id is None:
                    payment_id = payment.get("id")

                if payment_id is None:

                    logger.error(
                        "%s received a payment without an ID.",
                        task_name
                    )

                    continue

                result = handler(payment_id)

                if (
                    result.get("success")
                    and not result.get("skipped")
                ):

                    processed += 1

            except Exception:

                logger.exception(
                    "%s failed for payment %s.",
                    task_name,
                    payment_id
                )

        return processed

    def recover_confirmed_payments(self):

        return self._process_batch(
            loader=lambda: (
                resolution_repository.get_pending_resolutions(
                    limit=self.batch_size
                )
            ),
            handler=(
                unknown_resolution.recover_confirmed_payment
            ),
            task_name="Confirmed resolution recovery"
        )

    def schedule_stale_payments(self):

        return self._process_batch(
            loader=lambda: (
                stale_payment_repository.get_stale_sent_payments(
                    wait_seconds=self.stale_wait_seconds,
                    limit=self.batch_size
                )
            ),
            handler=lambda payment_id: (
                stale_payment_recovery.recover_stale_sent_payment(
                    payment_id,
                    wait_seconds=self.stale_wait_seconds
                )
            ),
            task_name="Stale payment recovery"
        )

    def resolve_due_payments(self):

        return self._process_batch(
            loader=lambda: (
                payment_repository.get_due_unknown_payments(
                    limit=self.batch_size
                )
            ),
            handler=(
                unknown_resolution.resolve_unknown_payment
            ),
            task_name="Unknown payment status query"
        )

    def process_once(self):

        recovered = self.recover_confirmed_payments()

        scheduled = self.schedule_stale_payments()

        queried = self.resolve_due_payments()

        return {
            "recovered": recovered,
            "scheduled": scheduled,
            "queried": queried
        }

    def run_forever(self):

        logger.info(
            "Payment resolution worker started."
        )

        while not self.stop_event.is_set():

            try:

                self.process_once()

            except Exception:

                logger.exception(
                    "Payment resolution cycle failed."
                )

            self.stop_event.wait(
                self.poll_interval
            )

        logger.info(
            "Payment resolution worker stopped."
        )


def main():

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s %(message)s"
        )
    )

    worker = PaymentResolutionWorker()

    def shutdown(_signum, _frame):

        worker.stop()

    signal.signal(
        signal.SIGINT,
        shutdown
    )

    signal.signal(
        signal.SIGTERM,
        shutdown
    )

    worker.run_forever()


if __name__ == "__main__":

    main()