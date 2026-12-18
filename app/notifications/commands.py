from abc import ABC, abstractmethod

from app.notifications.channels import NotificationChannel
from app.notifications.retry import DeliveryResult, send_with_retry


class NotificationCommand(ABC):

    @abstractmethod
    def execute(self) -> DeliveryResult:
        pass


class SendNotificationCommand(NotificationCommand):

    def __init__(
        self,
        channel: NotificationChannel,
        recipient: str,
        message: str,
        max_retries: int = 3,
    ):
        self.channel = channel
        self.recipient = recipient
        self.message = message
        self.max_retries = max_retries

    def execute(self) -> DeliveryResult:
        return send_with_retry(
            self.channel,
            self.recipient,
            self.message,
            self.max_retries,
        )