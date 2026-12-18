import pytest

from app.notifications.channels import (
    EmailChannel,
    PushChannel,
    SMSChannel,
)


@pytest.mark.parametrize(
    "channel_class, recipient",
    [
        (SMSChannel, "01012345678"),
        (EmailChannel, "customer@example.com"),
        (PushChannel, "device-001"),
    ],
)
def test_successful_delivery(channel_class, recipient):
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        return True

    channel = channel_class(fake_provider)

    result = channel.send(recipient, "Payment successful")

    assert result is True
    assert calls == [(recipient, "Payment successful")]


@pytest.mark.parametrize(
    "channel_class, recipient",
    [
        (SMSChannel, "01012345678"),
        (EmailChannel, "customer@example.com"),
        (PushChannel, "device-001"),
    ],
)
def test_failed_delivery(channel_class, recipient):

    def fake_provider(recipient, message):
        return False

    channel = channel_class(fake_provider)

    result = channel.send(recipient, "Payment successful")

    assert result is False