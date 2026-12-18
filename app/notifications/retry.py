from dataclasses import dataclass

from app.notifications.channels import NotificationChannel


@dataclass
class DeliveryResult:
    status: str
    retry_count: int | None


def send_with_retry(
    channel: NotificationChannel,
    recipient: str,
    message: str,
    max_retries: int = 3,
) -> DeliveryResult:
    if not 0 <= max_retries <= 3:
        raise ValueError("max_retries must be between 0 and 3")

    for retry_count in range(max_retries + 1):
        try:
            if channel.send(recipient, message):
                return DeliveryResult("SENT", retry_count)
        except (ConnectionError, TimeoutError):
            continue

    return DeliveryResult("UNDELIVERED", max_retries)