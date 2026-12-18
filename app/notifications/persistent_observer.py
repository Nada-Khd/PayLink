from app.notifications.observer import (
    PaymentEvent,
    PaymentObserver,
)
from app.notifications.persistent_service import (
    PersistentNotificationService,
)


class PersistentNotificationObserver(PaymentObserver):

    def __init__(
        self,
        service: PersistentNotificationService,
    ):
        self.service = service

    def update(self, event: PaymentEvent) -> None:

        if event.event_id is None:
            raise ValueError(
                "Payment event ID is required."
            )

        self.service.process_event(
            event.event_id
        )