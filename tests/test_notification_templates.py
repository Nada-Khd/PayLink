from decimal import Decimal

import pytest

from app.notifications.templates import (
    payment_failure_message,
    payment_pending_message,
    payment_refund_message,
    payment_rejection_message,
    payment_success_message,
)


def test_payment_success_message():
    message = payment_success_message(
        payment_reference="PAY-001",
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
    )

    assert message == (
        "Your payment of 350.00 EGP to ElectroCo "
        "was successful. Reference: PAY-001."
    )

def test_payment_failure_message():
    message = payment_failure_message(
        payment_reference="PAY-002",
        biller_name="AquaCo",
        amount=Decimal("200.00"),
        failure_reason="Invalid customer account number",
    )

    assert message == (
        "Your payment of 200.00 EGP to AquaCo was unsuccessful. "
        "Reason: Invalid customer account number. "
        "Reference: PAY-002."
    )

def test_payment_rejection_message():
    message = payment_rejection_message(
        payment_reference="PAY-003",
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        rejection_reason="Daily payment limit exceeded",
    )

    assert message == (
        "Your payment of 350.00 EGP to ElectroCo was rejected. "
        "Reason: Daily payment limit exceeded. "
        "Reference: PAY-003."
    )

def test_insufficient_balance_message():
    message = payment_rejection_message(
        payment_reference="PAY-004",
        biller_name="ElectroCo",
        amount=Decimal("500.00"),
        rejection_reason="Insufficient wallet balance",
    )

    assert message == (
        "Your payment of 500.00 EGP to ElectroCo was rejected. "
        "Reason: Insufficient wallet balance. "
        "Reference: PAY-004."
    )

def test_payment_pending_message():
    message = payment_pending_message(
        payment_reference="PAY-005",
        biller_name="AquaCo",
        amount=Decimal("250.00"),
    )

    assert message == (
        "Your payment of 250.00 EGP to AquaCo "
        "is still being processed. Reference: PAY-005."
    )

def test_payment_refund_message():
    message = payment_refund_message(
        payment_reference="PAY-006",
        biller_name="ElectroCo",
        refunded_amount=Decimal("305.00"),
    )

    assert message == (
        "A refund of 305.00 EGP for your payment to ElectroCo "
        "has been returned to your wallet. Reference: PAY-006."
    )

def test_payment_success_message_arabic():
    message = payment_success_message(
        payment_reference="PAY-001",
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        language="AR",
    )

    assert message == (
        "تم دفع مبلغ 350.00 جنيه مصري إلى ElectroCo بنجاح. "
        "الرقم المرجعي: PAY-001."
    )

def test_payment_failure_message_arabic():
    message = payment_failure_message(
        payment_reference="PAY-002",
        biller_name="AquaCo",
        amount=Decimal("200.00"),
        failure_reason="رقم حساب العميل غير صحيح",
        language="AR",
    )

    assert message == (
        "فشل دفع مبلغ 200.00 جنيه مصري إلى AquaCo. "
        "السبب: رقم حساب العميل غير صحيح. "
        "الرقم المرجعي: PAY-002."
    )


def test_payment_rejection_message_arabic():
    message = payment_rejection_message(
        payment_reference="PAY-003",
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        rejection_reason="تم تجاوز الحد اليومي للدفع",
        language="AR",
    )

    assert message == (
        "تم رفض دفع مبلغ 350.00 جنيه مصري إلى ElectroCo. "
        "السبب: تم تجاوز الحد اليومي للدفع. "
        "الرقم المرجعي: PAY-003."
    )


def test_payment_pending_message_arabic():
    message = payment_pending_message(
        payment_reference="PAY-005",
        biller_name="AquaCo",
        amount=Decimal("250.00"),
        language="AR",
    )

    assert message == (
        "عملية دفع مبلغ 250.00 جنيه مصري إلى AquaCo "
        "لا تزال قيد المعالجة. "
        "الرقم المرجعي: PAY-005."
    )

def test_payment_refund_message_arabic():
    message = payment_refund_message(
        payment_reference="PAY-006",
        biller_name="ElectroCo",
        refunded_amount=Decimal("305.00"),
        language="AR",
    )

    assert message == (
        "تم رد مبلغ 305.00 جنيه مصري إلى محفظتك "
        "عن عملية الدفع إلى ElectroCo. "
        "الرقم المرجعي: PAY-006."
    )

def test_unsupported_language():
    with pytest.raises(ValueError, match="Unsupported language"):
        payment_success_message(
            payment_reference="PAY-001",
            biller_name="ElectroCo",
            amount=Decimal("350.00"),
            language="FR",
        )


def test_lowercase_arabic_language():
    message = payment_success_message(
        payment_reference="PAY-001",
        biller_name="ElectroCo",
        amount=Decimal("350.00"),
        language="ar",
    )

    assert message == (
        "تم دفع مبلغ 350.00 جنيه مصري إلى ElectroCo بنجاح. "
        "الرقم المرجعي: PAY-001."
    )


def test_insufficient_balance_message_arabic():
    message = payment_rejection_message(
        payment_reference="PAY-004",
        biller_name="ElectroCo",
        amount=Decimal("500.00"),
        rejection_reason="الرصيد غير كافٍ",
        language="AR",
    )

    assert message == (
        "تم رفض دفع مبلغ 500.00 جنيه مصري إلى ElectroCo. "
        "السبب: الرصيد غير كافٍ. "
        "الرقم المرجعي: PAY-004."
    )