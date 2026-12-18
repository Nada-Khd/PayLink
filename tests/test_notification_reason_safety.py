from decimal import Decimal

import pytest

from app.notifications.templates import (
    payment_failure_message,
    payment_rejection_message,
)


@pytest.mark.parametrize(
    "template",
    [payment_failure_message, payment_rejection_message],
)
@pytest.mark.parametrize("language", ["EN", "AR"])
def test_internal_reason_is_not_exposed(template, language):
    internal_reason = (
        "Database connection failed: "
        "password=SECRET123; server=internal-db"
    )

    message = template(
        "PAY-123",
        "ElectroCo",
        Decimal("300.00"),
        internal_reason,
        language,
    )

    assert "SECRET123" not in message
    assert "internal-db" not in message
    assert internal_reason not in message
    assert "PAY-123" in message
    assert "300.00" in message

    if language == "AR":
        assert "تعذر إتمام عملية الدفع" in message
    else:
        assert "The payment could not be processed" in message


@pytest.mark.parametrize(
    "template",
    [payment_failure_message, payment_rejection_message],
)
def test_known_reason_is_preserved(template):
    message = template(
        "PAY-123",
        "ElectroCo",
        Decimal("300.00"),
        "Hold funds: Insufficient funds.",
    )

    assert "Reason: Insufficient funds." in message


def test_known_reason_is_translated():
    message = payment_rejection_message(
        "PAY-123",
        "ElectroCo",
        Decimal("300.00"),
        "Insufficient funds.",
        "AR",
    )

    assert "الرصيد غير كافٍ" in message
    assert "Insufficient funds" not in message


def test_reason_with_extra_details_is_not_exposed():
    message = payment_failure_message(
        "PAY-123",
        "ElectroCo",
        Decimal("300.00"),
        "Insufficient funds. Internal account ID: 123456",
    )

    assert "123456" not in message
    assert "The payment could not be processed" in message