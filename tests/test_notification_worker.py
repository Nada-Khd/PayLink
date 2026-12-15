from unittest.mock import Mock, patch

import pytest

from app.notifications.worker import create_worker


@pytest.mark.parametrize(
    "status",
    ["SENT", "UNDELIVERED"],
)
def test_worker_accepts_terminal_result(status):

    with patch(
        "app.notifications.worker.PersistentNotificationService"
    ) as factory:

        service = factory.return_value

        service.process_event.return_value = {
            "success": True,
            "notifications": {
                "SMS": {
                    "notification": {
                        "status": status,
                    },
                },
            },
        }

        worker = create_worker()

        worker.handler(42)

        service.process_event.assert_called_once_with(
            42,
            recover_pending=True,
        )


def test_worker_rejects_pending_result():

    with patch(
        "app.notifications.worker.PersistentNotificationService"
    ) as factory:

        factory.return_value.process_event.return_value = {
            "success": True,
            "notifications": {
                "SMS": {
                    "notification": {
                        "status": "PENDING",
                    },
                },
            },
        }

        with pytest.raises(RuntimeError):
            create_worker().handler(42)


def test_worker_propagates_processing_error():

    with patch(
        "app.notifications.worker.PersistentNotificationService"
    ) as factory:

        factory.return_value.process_event = Mock(
            side_effect=RuntimeError("failure")
        )

        with pytest.raises(RuntimeError):
            create_worker().handler(42)