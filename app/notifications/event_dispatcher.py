import logging
import os
from decimal import Decimal

from app.notifications import notification_repository as repo
from app.notifications.channels import SMSChannel
from app.notifications.observer import (
    PaymentEvent,
    PaymentEventPublisher,
)
from app.notifications.persistent_observer import (
    PersistentNotificationObserver,
)
from app.notifications.persistent_service import (
    NOTIFIABLE_STATES,
    PersistentNotificationService,
)
from app.notifications.providers import mock_sms_provider
from app.notifications.service import NotificationService

logger = logging.getLogger(__name__)


class PaymentEventDispatcher:

    def __init__(
        self,
        publisher: PaymentEventPublisher,
    ):
        self.publisher = publisher

    def dispatch(self, event_id: int) -> None:

        event_data = repo.get_payment_event(event_id)

        if event_data is None:
            raise ValueError("Payment event not found.")

        status = event_data["status"]

        if status not in NOTIFIABLE_STATES:
            return

        amount = event_data["amount"]

        if status == "REFUNDED":
            amount = event_data["total"]

        event = PaymentEvent(
            payment_reference=event_data[
                "payment_reference"
            ],
            user_id=event_data["user_id"],
            biller_name=event_data["biller_name"],
            amount=Decimal(str(amount)),
            status=status,
            reason=event_data["reason"],
            event_id=event_id,
        )

        self.publisher.publish(event)


def create_event_dispatcher() -> PaymentEventDispatcher:

    notification_service = NotificationService(
        channels={
            "SMS": SMSChannel(mock_sms_provider),
        }
    )

    persistent_service = PersistentNotificationService(
        notification_service
    )

    observer = PersistentNotificationObserver(
        persistent_service
    )

    publisher = PaymentEventPublisher()

    publisher.subscribe(observer)

    return PaymentEventDispatcher(publisher)


def dispatch_payment_event(event_id: int) -> None:

    try:
        dispatcher = create_event_dispatcher()

        dispatcher.dispatch(event_id)

    except Exception:
        logger.exception(
            "Could not dispatch payment event %s",
            event_id,
        )

def dispatch_committed_payment_event(
    event_id: int | None,
) -> None:

    if event_id is None:
        return

    enabled = os.getenv(
        "PAYLINK_NOTIFICATIONS_ENABLED",
        "false",
    ).strip().lower()

    if enabled != "true":
        return

    dispatch_payment_event(event_id)