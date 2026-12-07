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
    for retry_count in range(max_retries + 1):
        if channel.send(recipient, message):
            return DeliveryResult("SENT", retry_count)

    return DeliveryResult("UNDELIVERED", max_retries)