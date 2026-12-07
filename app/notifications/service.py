from app.notifications.observer import PaymentEvent
from app.notifications.templates import (
    payment_failure_message,
    payment_pending_message,
    payment_refund_message,
    payment_rejection_message,
    payment_success_message,
)


class NotificationService:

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