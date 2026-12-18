
from datetime import datetime

from app.payments import payment_repository

MAX_IDEMPOTENCY_KEY_LENGTH = 150


def validate_idempotency_key(idempotency_key):
    """Validate and return the idempotency key as a clean string."""
    if not isinstance(idempotency_key, str):
        raise ValueError("An idempotency key is required.")  # noqa: TRY004

    key = idempotency_key.strip()

    if not key:
        raise ValueError("An idempotency key is required.")

    if len(key) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise ValueError(
            f"Idempotency key cannot exceed {MAX_IDEMPOTENCY_KEY_LENGTH} characters."
        )

    return key


def check_duplicate_payment(
    payer_user_id,
    idempotency_key,
    inquiry_id
):
    """
    Find an earlier payment for the same customer and idempotency key.

    The database has a permanent UNIQUE(payer_user_id, idempotency_key)
    constraint. Therefore an expired key cannot be reused without changing
    that database constraint. An unexpired matching request returns the
    original payment instead of creating another one.
    """
    key = validate_idempotency_key(idempotency_key)

    existing = payment_repository.get_payment_by_idempotency(
        payer_user_id,
        key
    )

    if existing is None:
        return {
            "success": True,
            "duplicate": False,
            "payment": None,
            "idempotency_key": key
        }

    if existing["inquiry_id"] != inquiry_id:
        return {
            "success": False,
            "duplicate": True,
            "message": (
                "This idempotency key was already used for a different inquiry. "
                "Use a new key."
            ),
            "payment": existing
        }

    expires_at = existing.get("idempotency_expires_at")
    if expires_at is not None and expires_at <= datetime.utcnow():  # noqa: DTZ003
        return {
            "success": False,
            "duplicate": True,
            "message": (
                "This idempotency key has expired. Because the database has a "
                "unique constraint on customer and key, use a new key."
            ),
            "payment": existing
        }

    return {
        "success": True,
        "duplicate": True,
        "message": "This payment request was already received.",
        "payment": existing,
        "idempotency_key": key
    }


def callback_already_received(biller_id, external_reference):
    """Return True if this biller callback reference has already been stored."""
    if not external_reference:
        raise ValueError("Callback external reference is required.")

    return payment_repository.callback_exists(
        biller_id,
        str(external_reference).strip()
    )
