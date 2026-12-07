from app.notifications.observer import PaymentEvent


class NotificationService:

    def build_message(
        self,
        event: PaymentEvent,
        language: str = "EN",
    ) -> str:
        raise NotImplementedError