from collections.abc import Callable

from app.notifications.observer import PaymentEvent, PaymentObserver
from app.notifications.service import CustomerContact, NotificationService


class NotificationObserver(PaymentObserver):

    def __init__(
        self,
        service: NotificationService,
        customer_lookup: Callable[[int], CustomerContact],
    ):
        self.service = service
        self.customer_lookup = customer_lookup

    def update(self, event: PaymentEvent) -> None:
        contact = self.customer_lookup(event.user_id)

        self.service.send_notification(event, contact)