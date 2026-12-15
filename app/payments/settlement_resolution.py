from decimal import Decimal


def resolve_from_settlement(
    payment_id: int,
    biller_id: int,
    reference: str,
    amount: Decimal,
    result: str,
) -> dict:
    """Resolve an unknown payment using a confirmed settlement entry."""

    if result not in {"SUCCESS", "FAILED"}:
        raise ValueError("Invalid settlement result.")

    if not isinstance(amount, Decimal):
        raise TypeError("Settlement amount must be a Decimal.")

    if not amount.is_finite() or amount <= 0:
        raise ValueError("Invalid settlement amount.")

    from app.payments.payment_state import UNKNOWN

    from app.payments import (
        payment_repository,
        resolution_repository,
        unknown_resolution,
    )

    with payment_repository.payment_processing_lock(payment_id):
        payment = payment_repository.get_payment_context(payment_id)

        if payment is None:
            raise ValueError("Payment not found.")

        if payment["biller_id"] != biller_id:
            raise ValueError("Settlement biller does not match.")

        if payment["reference"] != reference:
            raise ValueError("Settlement reference does not match.")

        if Decimal(str(payment["amount"])) != amount:
            raise ValueError("Settlement amount does not match.")

        if payment["state"] != UNKNOWN:
            return {
                "success": True,
                "resolved": False,
                "skipped": True,
                "payment": payment,
                "message": "Payment is not in UNKNOWN state.",
            }

        confirmed = resolution_repository.get_confirmed_result(
            payment_id
        )

        if (
            confirmed is not None
            and confirmed["confirmed_biller_result"] != result
        ):
            raise ValueError(
                "Settlement conflicts with confirmed biller result."
            )

        callback_result = (
            unknown_resolution.get_recorded_callback_result(payment_id)
        )

        if callback_result is not None and callback_result != result:
            raise ValueError(
                "Settlement conflicts with recorded callback."
            )

        hold_status = unknown_resolution.get_hold_status(payment_id)

        valid_hold_statuses = (
            {"ACTIVE", "CAPTURED"}
            if result == "SUCCESS"
            else {"ACTIVE", "RELEASED"}
        )

        if hold_status not in valid_hold_statuses:
            raise RuntimeError(
                "Settlement result conflicts with wallet hold."
            )

        resolution_repository.record_confirmed_result(
            payment_id,
            result,
            "SETTLEMENT",
        )

    return unknown_resolution.recover_confirmed_payment(payment_id)