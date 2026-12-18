import logging
from dataclasses import dataclass

from app.notifications.channels import NotificationChannel
from app.notifications.commands import SendNotificationCommand
from app.notifications.observer import PaymentEvent
from app.notifications.retry import DeliveryResult
from app.notifications.templates import (
    payment_failure_message,
    payment_pending_message,
    payment_refund_message,
    payment_rejection_message,
    payment_success_message,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CustomerContact:
    phone: str
    email: str | None = None
    push_token: str | None = None
    language: str = "EN"


class NotificationService:

    def __init__(
        self,
        channels: dict[str, NotificationChannel] | None = None,
    ):
        self.channels = channels if channels is not None else {}

    def build_message(
        self,
        event: PaymentEvent,
        language: str = "EN",
    ) -> str:
        reference = event.payment_reference
        biller = event.biller_name
        amount = event.amount

        if event.status == "COMPLETED":
            return payment_success_message(
                reference, biller, amount, language
            )

        if event.status == "FAILED":
            if not event.reason:
                raise ValueError("Failure reason is required")

            return payment_failure_message(
                reference, biller, amount, event.reason, language
            )

        if event.status == "REJECTED":
            if not event.reason:
                raise ValueError("Rejection reason is required")

            return payment_rejection_message(
                reference, biller, amount, event.reason, language
            )

        if event.status == "UNKNOWN":
            return payment_pending_message(
                reference, biller, amount, language
            )

        if event.status == "REFUNDED":
            return payment_refund_message(
                reference, biller, amount, language
            )

        raise ValueError(f"Unsupported payment status: {event.status}")

    def build_commands(
        self,
        event: PaymentEvent,
        contact: CustomerContact,
    ) -> dict[str, SendNotificationCommand]:

        if not contact.phone:
            raise ValueError("Customer phone number is required")

        message = self.build_message(event, contact.language)

        recipients = {
            "SMS": contact.phone,
            "EMAIL": contact.email,
            "PUSH": contact.push_token,
        }

        commands = {}

        for name, recipient in recipients.items():
            if not recipient:
                continue

            if name not in self.channels:
                raise ValueError(f"Channel not configured: {name}")

            commands[name] = SendNotificationCommand(
                channel=self.channels[name],
                recipient=recipient,
                message=message,
            )

        return commands

    def send_notification(
        self,
        event: PaymentEvent,
        contact: CustomerContact,
    ) -> dict[str, DeliveryResult]:

        commands = self.build_commands(event, contact)

        results = {}

        for name, command in commands.items():
            try:
                results[name] = command.execute()
            except Exception:
                logger.exception(
                    "Notification command failed for channel %s",
                    name,
                )
                results[name] = DeliveryResult("ERROR", None)

        return results