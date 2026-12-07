from decimal import Decimal


def _normalize_language(language: str) -> str:
    language = language.upper()

    if language not in ("EN", "AR"):
        raise ValueError(f"Unsupported language: {language}")

    return language


def _format_payment_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
    outcome: str,
) -> str:
    return (
        f"Your payment of {amount:.2f} EGP "
        f"to {biller_name} {outcome} "
        f"Reference: {payment_reference}."
    )


def payment_success_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
    language: str = "EN",
) -> str:
    """Generate a customer notification for a successful payment."""
    if _normalize_language(language) == "AR":
        return (
            f"تم دفع مبلغ {amount:.2f} جنيه مصري "
            f"إلى {biller_name} بنجاح. "
            f"الرقم المرجعي: {payment_reference}."
        )

    return _format_payment_message(
        payment_reference,
        biller_name,
        amount,
        "was successful.",
    )


def payment_failure_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
    failure_reason: str,
    language: str = "EN",
) -> str:
    """Generate a customer notification for a failed payment."""
    if _normalize_language(language) == "AR":
        return (
            f"فشل دفع مبلغ {amount:.2f} جنيه مصري إلى {biller_name}. "
            f"السبب: {failure_reason}. "
            f"الرقم المرجعي: {payment_reference}."
        )

    return _format_payment_message(
        payment_reference,
        biller_name,
        amount,
        f"was unsuccessful. Reason: {failure_reason}.",
    )


def payment_rejection_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
    rejection_reason: str,
    language: str = "EN",
) -> str:
    """Generate a customer notification for a rejected payment."""
    if _normalize_language(language) == "AR":
        return (
            f"تم رفض دفع مبلغ {amount:.2f} جنيه مصري إلى {biller_name}. "
            f"السبب: {rejection_reason}. "
            f"الرقم المرجعي: {payment_reference}."
        )

    return _format_payment_message(
        payment_reference,
        biller_name,
        amount,
        f"was rejected. Reason: {rejection_reason}.",
    )


def payment_pending_message(
    payment_reference: str,
    biller_name: str,
    amount: Decimal,
    language: str = "EN",
) -> str:
    """Generate a customer notification for a pending payment."""
    if _normalize_language(language) == "AR":
        return (
            f"عملية دفع مبلغ {amount:.2f} جنيه مصري إلى {biller_name} "
            "لا تزال قيد المعالجة. "
            f"الرقم المرجعي: {payment_reference}."
        )

    return _format_payment_message(
        payment_reference,
        biller_name,
        amount,
        "is still being processed.",
    )


def payment_refund_message(
    payment_reference: str,
    biller_name: str,
    refunded_amount: Decimal,
    language: str = "EN",
) -> str:
    """Generate a customer notification for a refunded payment."""
    if _normalize_language(language) == "AR":
        return (
            f"تم رد مبلغ {refunded_amount:.2f} جنيه مصري إلى محفظتك "
            f"عن عملية الدفع إلى {biller_name}. "
            f"الرقم المرجعي: {payment_reference}."
        )

    return (
        f"A refund of {refunded_amount:.2f} EGP "
        f"for your payment to {biller_name} "
        f"has been returned to your wallet. "
        f"Reference: {payment_reference}."
    )