from decimal import Decimal

import pytest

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


@pytest.mark.parametrize(
    "status, reason, expected_text",
    [
        ("COMPLETED", None, "was successful"),
        ("FAILED", "Biller refused", "Biller refused"),
        ("REJECTED", "Insufficient balance", "Insufficient balance"),
        ("UNKNOWN", None, "still being processed"),
        ("REFUNDED", None, "returned to your wallet"),
    ],
)
def test_payment_status_notification(status, reason, expected_text):
    messages = []

    def fake_provider(recipient, message):
        messages.append(message)
        return True

    def fake_customer_lookup(user_id):
        return CustomerContact(
            phone="01012345678",
            push_token="device-001",
        )

    service = NotificationService({
        "SMS": SMSChannel(fake_provider),
        "PUSH": PushChannel(fake_provider),
    })

    observer = NotificationObserver(service, fake_customer_lookup)

    publisher = PaymentEventPublisher()
    publisher.subscribe(observer)

    event = PaymentEvent(
        payment_reference="PAY-001",
        user_id=1,
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        status=status,
        reason=reason,
    )

    publisher.publish(event)

    assert len(messages) == 2

    for message in messages:
        assert expected_text in message
        assert "PAY-001" in message
        assert "350.00" in message


def test_arabic_notification_pipeline():
    messages = []

    def fake_provider(recipient, message):
        messages.append(message)
        return True

    def fake_customer_lookup(user_id):
        return CustomerContact(
            phone="01012345678",
            push_token="device-001",
            language="AR",
        )

    service = NotificationService({
        "SMS": SMSChannel(fake_provider),
        "PUSH": PushChannel(fake_provider),
    })

    observer = NotificationObserver(service, fake_customer_lookup)

    publisher = PaymentEventPublisher()
    publisher.subscribe(observer)

    event = PaymentEvent(
        payment_reference="PAY-001",
        user_id=1,
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        status="COMPLETED",
    )

    publisher.publish(event)

    assert len(messages) == 2

    for message in messages:
        assert "بنجاح" in message
        assert "جنيه مصري" in message
        assert "PAY-001" in message


@pytest.mark.parametrize(
    "responses, expected_attempts",
    [
        ([False, True], 2),
        ([False, False, False, False], 4),
    ],
)
def test_sms_failure_pipeline(responses, expected_attempts):
    sms_calls = []
    email_calls = []
    push_calls = []

    outcomes = iter(responses)

    def sms_provider(recipient, message):
        sms_calls.append((recipient, message))
        return next(outcomes)

    def email_provider(recipient, message):
        email_calls.append((recipient, message))
        return True

    def push_provider(recipient, message):
        push_calls.append((recipient, message))
        return True

    def fake_customer_lookup(user_id):
        return CustomerContact(
            phone="01012345678",
            email="customer@example.com",
            push_token="device-001",
        )

    service = NotificationService({
        "SMS": SMSChannel(sms_provider),
        "EMAIL": EmailChannel(email_provider),
        "PUSH": PushChannel(push_provider),
    })

    observer = NotificationObserver(service, fake_customer_lookup)

    publisher = PaymentEventPublisher()
    publisher.subscribe(observer)

    event = PaymentEvent(
        payment_reference="PAY-001",
        user_id=1,
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        status="COMPLETED",
    )

    publisher.publish(event)

    assert len(sms_calls) == expected_attempts
    assert len(email_calls) == 1
    assert len(push_calls) == 1

    assert event.status == "COMPLETED"


def test_unexpected_provider_error_pipeline(caplog):
    calls = []

    def sms_provider(recipient, message):
        calls.append("SMS")
        raise RuntimeError("Provider unavailable")

    def push_provider(recipient, message):
        calls.append("PUSH")
        return True

    def fake_customer_lookup(user_id):
        return CustomerContact(
            phone="01012345678",
            push_token="device-001",
        )

    service = NotificationService({
        "SMS": SMSChannel(sms_provider),
        "PUSH": PushChannel(push_provider),
    })

    observer = NotificationObserver(service, fake_customer_lookup)

    publisher = PaymentEventPublisher()
    publisher.subscribe(observer)

    event = PaymentEvent(
        payment_reference="PAY-001",
        user_id=1,
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        status="COMPLETED",
    )

    publisher.publish(event)

    assert calls == ["SMS", "PUSH"]
    assert "Provider unavailable" in caplog.text
    assert event.status == "COMPLETED"


def test_customer_lookup_failure_pipeline(caplog):
    provider_calls = []

    def fake_provider(recipient, message):
        provider_calls.append((recipient, message))
        return True

    def failing_customer_lookup(user_id):
        raise LookupError("Customer not found")

    service = NotificationService({
        "SMS": SMSChannel(fake_provider),
    })

    observer = NotificationObserver(
        service,
        failing_customer_lookup,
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

    publisher.publish(event)

    assert provider_calls == []
    assert "Customer not found" in caplog.text
    assert event.status == "COMPLETED"