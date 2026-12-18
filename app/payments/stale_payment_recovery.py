from app.payments import (
    payment_repository,
    stale_payment_repository,
)


def recover_stale_sent_payment(
    payment_id,
    wait_seconds=60
):

    """Schedule status queries for an overdue biller response."""

    with payment_repository.payment_processing_lock(
        payment_id
    ):

        payment = payment_repository.get_payment_context(
            payment_id
        )

        if payment is None:

            raise ValueError("Payment not found.")

        eligible = (
            stale_payment_repository.is_sent_payment_stale(
                payment_id,
                wait_seconds
            )
        )

        if not eligible:

            return {
                "success": True,
                "scheduled": False,
                "skipped": True,
                "payment": payment,
                "message": (
                    "Payment is not eligible for stale recovery."
                )
            }

        updated = payment_repository.mark_payment_unknown(
            payment_id,
            "Biller confirmation was not received in time."
        )

        return {
            "success": True,
            "scheduled": True,
            "skipped": False,
            "payment": updated,
            "message": "Payment status query scheduled."
        }