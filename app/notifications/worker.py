
import logging

from app.events.worker import OutboxWorker, run_worker
from app.notifications.channels import PushChannel, SMSChannel
from app.notifications.persistent_service import PersistentNotificationService
from app.notifications.providers import (
    mock_push_provider,
    mock_sms_provider,
)
from app.notifications.service import NotificationService


def create_worker() -> OutboxWorker:
    service = PersistentNotificationService(
        NotificationService(
            channels={
                "SMS": SMSChannel(mock_sms_provider),
                "PUSH": PushChannel(mock_push_provider),
            }
        )
    )

    def handle(event_id: int) -> None:
        result = service.process_event(
            event_id,
            recover_pending=True,
        )

        if not result["success"]:
            raise RuntimeError(
                "Notification processing failed."
            )

        for entry in result["notifications"].values():
            if entry["notification"]["status"] not in {
                "SENT",
                "UNDELIVERED",
            }:
                raise RuntimeError(
                    "Notification delivery result is not final."
                )

    return OutboxWorker(
        "NOTIFICATIONS",
        handle,
        lease_seconds=300,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run_worker(create_worker())


if __name__ == "__main__":
    main()
