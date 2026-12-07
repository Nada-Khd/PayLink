from decimal import Decimal

from app.notifications.channels import EmailChannel, PushChannel, SMSChannel
from app.notifications.notification_observer import NotificationObserver
from app.notifications.observer import PaymentEvent, PaymentEventPublisher
from app.notifications.service import CustomerContact, NotificationService


def test_payment_event_triggers_notification():
    provider_calls = []
    lookup_calls = []

    def fake_provider(recipient, message):
        provider_calls.append((recipient, message))
        return True

    def fake_customer_lookup(user_id):
        lookup_calls.append(user_id)

        return CustomerContact(
            phone="01012345678",
            email="customer@example.com",
            push_token="device-001",
            language="EN",
        )

    service = NotificationService({
        "SMS": SMSChannel(fake_provider),
        "EMAIL": EmailChannel(fake_provider),
        "PUSH": PushChannel(fake_provider),
    })

    observer = NotificationObserver(
        service,
        fake_customer_lookup,
    )

    publisher = PaymentEventPublisher()
    publisher.subscribe(observer)

    event = PaymentEvent(
        payment_reference="PAY-001",
        user_id=1,
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        status="COMPLETED",
    )

    assert provider_calls == []
    assert lookup_calls == []

    publisher.publish(event)

    assert lookup_calls == [1]

    expected_message = (
        "Your payment of 350.00 EGP "
        "to ElectroCo was successful. "
        "Reference: PAY-001."
    )

    assert provider_calls == [
        ("01012345678", expected_message),
        ("customer@example.com", expected_message),
        ("device-001", expected_message),
    ]