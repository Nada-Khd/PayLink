from dataclasses import dataclass

from app.notifications.channels import NotificationChannel


@dataclass
class DeliveryResult:
    status: str
    retry_count: int


def send_with_retry(
    channel: NotificationChannel,
    recipient: str,
    message: str,
    max_retries: int = 3,
) -> DeliveryResult:
    raise NotImplementedError