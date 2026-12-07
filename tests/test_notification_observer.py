from decimal import Decimal

from app.notifications.observer import (
    PaymentEvent,
    PaymentEventPublisher,
    PaymentObserver,
)


class FakeObserver(PaymentObserver):

    def __init__(self):
        self.received_events = []

    def update(self, event: PaymentEvent) -> None:
        self.received_events.append(event)


def create_payment_event():
    return PaymentEvent(
        payment_reference="PAY-001",
        user_id=1,
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        status="COMPLETED",
    )


def test_publisher_notifies_observer():
    publisher = PaymentEventPublisher()
    observer = FakeObserver()
    event = create_payment_event()

    publisher.subscribe(observer)
    publisher.publish(event)

    assert observer.received_events == [event]


def test_publisher_notifies_multiple_observers():
    publisher = PaymentEventPublisher()
    observer1 = FakeObserver()
    observer2 = FakeObserver()
    event = create_payment_event()

    publisher.subscribe(observer1)
    publisher.subscribe(observer2)

    publisher.publish(event)

    assert observer1.received_events == [event]
    assert observer2.received_events == [event]


def test_unsubscribed_observer_receives_no_events():
    publisher = PaymentEventPublisher()
    observer = FakeObserver()
    event = create_payment_event()

    publisher.subscribe(observer)
    publisher.unsubscribe(observer)

    publisher.publish(event)

    assert observer.received_events == []


def test_duplicate_subscription_is_prevented():
    publisher = PaymentEventPublisher()
    observer = FakeObserver()
    event = create_payment_event()

    publisher.subscribe(observer)
    publisher.subscribe(observer)

    publisher.publish(event)

    assert observer.received_events == [event]


def test_publish_without_observers():
    publisher = PaymentEventPublisher()

    publisher.publish(create_payment_event())


def test_unsubscribe_unregistered_observer():
    publisher = PaymentEventPublisher()
    observer = FakeObserver()

    publisher.unsubscribe(observer)
    publisher.publish(create_payment_event())

    assert observer.received_events == []