
import logging
from decimal import Decimal

from app.notifications import notification_repository as repo
from app.notifications.observer import PaymentEvent
from app.notifications.retry import DeliveryResult
from app.notifications.service import (
    CustomerContact,
    NotificationService,
)

logger = logging.getLogger(__name__)


NOTIFIABLE_STATES = {
    "COMPLETED",
    "FAILED",
    "REJECTED",
    "UNKNOWN",
    "REFUNDED",
}


class PersistentNotificationService:

    def __init__(self, service: NotificationService):
        self.service = service

    def process_event(
        self, event_id: int, *, recover_pending: bool = False
    ) -> dict:
        """Process and persist notifications for a payment event."""

        event_data = repo.get_payment_event(event_id)

        if event_data is None:
            raise ValueError("Payment event not found.")

        status = event_data["status"]

        if status not in NOTIFIABLE_STATES:
            return {
                "success": True,
                "ignored": True,
                "event_id": event_id,
                "notifications": {},
            }

        amount = event_data["amount"]

        if status == "REFUNDED":
            amount = event_data["total"]

        event = PaymentEvent(
            payment_reference=event_data["payment_reference"],
            user_id=event_data["user_id"],
            biller_name=event_data["biller_name"],
            amount=Decimal(str(amount)),
            status=status,
            reason=event_data["reason"],
        )

        customer = repo.get_customer_contact(
            event.user_id
        )

        contact = CustomerContact(
            phone=customer.phone,
            email=(
                customer.email
                if "EMAIL" in self.service.channels
                else None
            ),
            push_token=(
                customer.push_token or f"device-{event.user_id}"
                if "PUSH" in self.service.channels
                else None
            ),
            language=customer.language,
        )

        commands = self.service.build_commands(
            event,
            contact,
        )

        notifications = {}

        for channel, command in commands.items():

            registration = repo.create_notification(
                user_id=event.user_id,
                payment_id=event_data["payment_id"],
                event_id=event_id,
                channel=channel,
                message=command.message,
            )

            notification = registration["notification"]

            if not registration["created"] and not (
                recover_pending and notification["status"] == "PENDING"
            ):
                notifications[channel] = {
                    "duplicate": True,
                    "notification": notification,
                }

                continue

            try:
                result = command.execute()

            except Exception:
                logger.exception(
                    "Notification delivery failed for "
                    "event %s, channel %s",
                    event_id,
                    channel,
                )

                result = DeliveryResult("ERROR", None)

            updated = repo.update_delivery_result(
                notification["id"],
                result,
            )

            notifications[channel] = {
                "duplicate": not registration["created"],
                "notification": updated,
            }

        return {
            "success": True,
            "ignored": False,
            "event_id": event_id,
            "notifications": notifications,
        }
