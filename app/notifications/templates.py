from decimal import Decimal


def _normalize_language(language: str) -> str:
    language = language.upper()

    if language not in ("EN", "AR"):
        raise ValueError(f"Unsupported language: {language}")

    return language


def _safe_payment_reason(reason: str, language: str) -> str:
    """Convert internal reasons into safe customer-facing messages."""

    language = _normalize_language(language)
    normalized = (reason or "").strip().lower().rstrip(".")

    safe_reasons = {
        "insufficient funds": (
            "Insufficient funds",
            "الرصيد غير كافٍ",
        ),
        "hold funds: insufficient funds": (
            "Insufficient funds",
            "الرصيد غير كافٍ",
        ),
        "insufficient balance": (
            "Insufficient balance",
            "الرصيد غير كافٍ",
        ),
        "hold funds: insufficient balance": (
            "Insufficient balance",
            "الرصيد غير كافٍ",
        ),
        "insufficient wallet balance": (
            "Insufficient wallet balance",
            "الرصيد غير كافٍ",
        ),
        "hold funds: insufficient wallet balance": (
            "Insufficient wallet balance",
            "الرصيد غير كافٍ",
        ),
        "the biller is disabled": (
            "Biller service is unavailable",
            "خدمة مقدم الفاتورة غير متاحة",
        ),
        "biller rejected payment": (
            "Biller rejected payment",
            "رفض مقدم الفاتورة عملية الدفع",
        ),
        "biller refused": (
            "Biller refused",
            "رفض مقدم الفاتورة عملية الدفع",
        ),
        "invalid account number": (
            "Invalid account number",
            "رقم الحساب غير صحيح",
        ),
        "invalid customer account number": (
            "Invalid customer account number",
            "رقم حساب العميل غير صحيح",
        ),
        "daily payment limit exceeded": (
            "Daily payment limit exceeded",
            "تم تجاوز الحد اليومي للدفع",
        ),
        "رقم حساب العميل غير صحيح": (
            "Invalid customer account number",
            "رقم حساب العميل غير صحيح",
        ),
        "تم تجاوز الحد اليومي للدفع": (
            "Daily payment limit exceeded",
            "تم تجاوز الحد اليومي للدفع",
        ),
        "الرصيد غير كافٍ": (
            "Insufficient funds",
            "الرصيد غير كافٍ",
        ),
    }

    fallback = (
        "The payment could not be processed",
        "تعذر إتمام عملية الدفع",
    )

    messages = safe_reasons.get(normalized, fallback)

    return messages[1] if language == "AR" else messages[0]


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

    failure_reason = _safe_payment_reason(
        failure_reason, language
    )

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

    rejection_reason = _safe_payment_reason(
        rejection_reason, language
    )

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