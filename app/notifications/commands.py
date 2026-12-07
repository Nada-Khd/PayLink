from abc import ABC, abstractmethod

from app.notifications.channels import NotificationChannel
from app.notifications.retry import DeliveryResult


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
        raise NotImplementedError