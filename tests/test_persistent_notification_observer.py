from decimal import Decimal
from unittest.mock import Mock

import pytest

from app.notifications.observer import (
    PaymentEvent,
    PaymentEventPublisher,
)
from app.notifications.persistent_observer import (
    PersistentNotificationObserver,
)
from app.notifications.persistent_service import (
    PersistentNotificationService,
)


def make_event(event_id=None):

    return PaymentEvent(
        payment_reference="PAY-TEST",
        user_id=1,
        biller_name="AquaCo",
        amount=Decimal("100.00"),
        status="COMPLETED",
        event_id=event_id,
    )


def test_persistent_observer_processes_event():

    service = Mock(
        spec=PersistentNotificationService
    )

    observer = PersistentNotificationObserver(
        service
    )

    observer.update(make_event(105))

    service.process_event.assert_called_once_with(
        105
    )


def test_persistent_observer_requires_event_id():

    service = Mock(
        spec=PersistentNotificationService
    )

    observer = PersistentNotificationObserver(
        service
    )

    with pytest.raises(
        ValueError,
        match="Payment event ID is required",
    ):
        observer.update(make_event())

    service.process_event.assert_not_called()


def test_publisher_notifies_persistent_observer():

    service = Mock(
        spec=PersistentNotificationService
    )

    observer = PersistentNotificationObserver(
        service
    )

    publisher = PaymentEventPublisher()

    publisher.subscribe(observer)

    publisher.publish(make_event(105))

    service.process_event.assert_called_once_with(
        105
    )


def test_notification_failure_does_not_escape_publisher():

    service = Mock(
        spec=PersistentNotificationService
    )

    service.process_event.side_effect = RuntimeError(
        "Notification database unavailable"
    )

    observer = PersistentNotificationObserver(
        service
    )

    publisher = PaymentEventPublisher()

    publisher.subscribe(observer)

    publisher.publish(make_event(105))

    service.process_event.assert_called_once_with(
        105
    )


def test_other_observers_continue_after_failure():

    failing_service = Mock(
        spec=PersistentNotificationService
    )

    working_service = Mock(
        spec=PersistentNotificationService
    )

    failing_service.process_event.side_effect = (
        RuntimeError("Notification failure")
    )

    publisher = PaymentEventPublisher()

    publisher.subscribe(
        PersistentNotificationObserver(
            failing_service
        )
    )

    publisher.subscribe(
        PersistentNotificationObserver(
            working_service
        )
    )

    publisher.publish(make_event(105))

    failing_service.process_event.assert_called_once_with(
        105
    )

    working_service.process_event.assert_called_once_with(
        105
    )