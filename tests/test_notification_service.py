from decimal import Decimal

import pytest

from app.notifications.observer import PaymentEvent
from app.notifications.service import NotificationService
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