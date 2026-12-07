import pytest

from app.notifications.channels import (
    EmailChannel,
    PushChannel,
    SMSChannel,
)
from app.notifications.commands import SendNotificationCommand


@pytest.mark.parametrize(
    "channel_class, recipient",
    [
        (SMSChannel, "01012345678"),
        (EmailChannel, "customer@example.com"),
        (PushChannel, "device-001"),
    ],
)
def test_execute_notification_command(channel_class, recipient):
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        return True

    channel = channel_class(fake_provider)

    command = SendNotificationCommand(
        channel,
        recipient,
        "Payment successful",
    )

    assert calls == []

    result = command.execute()

    assert result.status == "SENT"
    assert result.retry_count == 0
    assert calls == [(recipient, "Payment successful")]


def test_command_retries_failed_delivery():
    responses = iter([False, True])

    def fake_provider(recipient, message):
        return next(responses)

    channel = SMSChannel(fake_provider)

    command = SendNotificationCommand(
        channel,
        "01012345678",
        "Payment successful",
    )

    result = command.execute()

    assert result.status == "SENT"
    assert result.retry_count == 1


def test_command_respects_retry_limit():
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        return False

    channel = PushChannel(fake_provider)

    command = SendNotificationCommand(
        channel,
        "device-001",
        "Payment successful",
        max_retries=0,
    )

    result = command.execute()

    assert result.status == "UNDELIVERED"
    assert result.retry_count == 0
    assert len(calls) == 1