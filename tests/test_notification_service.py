from decimal import Decimal

import pytest

from app.notifications.channels import (
    EmailChannel,
    PushChannel,
    SMSChannel,
)
from app.notifications.observer import PaymentEvent
from app.notifications.service import (
    CustomerContact,
    NotificationService,
)
from app.notifications.templates import (
    payment_failure_message,
    payment_pending_message,
    payment_refund_message,
    payment_rejection_message,
    payment_success_message,
)


def create_event(status, reason=None):
    return PaymentEvent(
        payment_reference="PAY-001",
        user_id=1,
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        status=status,
        reason=reason,
    )


@pytest.mark.parametrize("language", ["EN", "AR"])
@pytest.mark.parametrize(
    "status, reason, template",
    [
        ("COMPLETED", None, payment_success_message),
        ("FAILED", "Biller refused", payment_failure_message),
        ("REJECTED", "Insufficient balance", payment_rejection_message),
        ("UNKNOWN", None, payment_pending_message),
        ("REFUNDED", None, payment_refund_message),
    ],
)
def test_build_message(status, reason, template, language):
    service = NotificationService()
    event = create_event(status, reason)

    args = [
        event.payment_reference,
        event.biller_name,
        event.amount,
    ]

    if reason is not None:
        args.append(reason)

    expected = template(*args, language=language)

    result = service.build_message(event, language)

    assert result == expected


def test_unsupported_payment_status():
    service = NotificationService()
    event = create_event("INITIATED")

    with pytest.raises(ValueError, match="status"):
        service.build_message(event)


@pytest.mark.parametrize("status", ["FAILED", "REJECTED"])
def test_missing_failure_reason(status):
    service = NotificationService()
    event = create_event(status)

    with pytest.raises(ValueError, match="reason"):
        service.build_message(event)


@pytest.mark.parametrize(
    "email, push_token, expected_channels",
    [
        ("customer@example.com", "device-001", {"SMS", "EMAIL", "PUSH"}),
        (None, "device-001", {"SMS", "PUSH"}),
        ("customer@example.com", None, {"SMS", "EMAIL"}),
        (None, None, {"SMS"}),
    ],
)
def test_build_commands(email, push_token, expected_channels):
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        return True

    channels = {
        "SMS": SMSChannel(fake_provider),
        "EMAIL": EmailChannel(fake_provider),
        "PUSH": PushChannel(fake_provider),
    }

    service = NotificationService(channels)
    event = create_event("COMPLETED")

    contact = CustomerContact(
        phone="01012345678",
        email=email,
        push_token=push_token,
        language="AR",
    )

    commands = service.build_commands(event, contact)

    assert set(commands) == expected_channels

    recipients = {
        "SMS": contact.phone,
        "EMAIL": contact.email,
        "PUSH": contact.push_token,
    }

    for name, command in commands.items():
        assert command.channel is channels[name]
        assert command.recipient == recipients[name]
        assert command.message == service.build_message(event, "AR")

    assert calls == []


def test_missing_channel_configuration():
    service = NotificationService()
    event = create_event("COMPLETED")
    contact = CustomerContact(phone="01012345678")

    with pytest.raises(ValueError, match="SMS"):
        service.build_commands(event, contact)


def test_missing_phone_number():
    service = NotificationService()
    event = create_event("COMPLETED")
    contact = CustomerContact(phone="")

    with pytest.raises(ValueError, match="phone"):
        service.build_commands(event, contact)