
from unittest.mock import patch

import pytest

from app.notifications.providers import mock_push_provider
from app.notifications.worker import create_worker


def test_mock_push_success():
    assert mock_push_provider(
        "device-1",
        "Payment completed.",
    ) is True


@pytest.mark.parametrize(
    "recipient, message",
    [
        ("", "Payment completed."),
        ("device-1", ""),
    ],
)
def test_mock_push_invalid_input(recipient, message):
    assert mock_push_provider(
        recipient,
        message,
    ) is False


def test_worker_configures_sms_and_push():

    with patch(
        "app.notifications.worker.PersistentNotificationService"
    ) as factory:

        create_worker()

        service = factory.call_args.args[0]

        assert set(service.channels) == {"SMS", "PUSH"}
