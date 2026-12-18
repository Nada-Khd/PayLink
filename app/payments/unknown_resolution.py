import logging

from sqlalchemy import text

from app import wallet as wallet_module
from app.billers.factory import create_biller_adapter
from app.database import engine
from app.payments import (
    payment_repository,
    resolution_repository,
)
from app.payments.payment_flow import _release_and_fail
from app.payments.payment_state import (
    COMPLETED,
    FAILED,
    REFUNDED,
    SENT_TO_BILLER,
    UNKNOWN,
)

logger = logging.getLogger(__name__)


def get_hold_status(payment_id):

    query = text("""
        SELECT status
        FROM dbo.payment_holds
        WHERE payment_id = :payment_id
    """)

    with engine.connect() as connection:

        return connection.execute(
            query,
            {"payment_id": payment_id}
        ).scalar_one_or_none()


def get_recorded_callback_result(payment_id):

    query = text("""
        SELECT DISTINCT result
        FROM dbo.biller_callbacks
        WHERE payment_id = :payment_id
    """)

    with engine.connect() as connection:

        results = connection.execute(
            query,
            {"payment_id": payment_id}
        ).scalars().all()

    if len(results) > 1:

        raise RuntimeError(
            "Conflicting biller results require manual investigation."
        )

    return results[0] if results else None


def _complete_payment(payment_id):

    result = wallet_module.capture_held_funds(
        payment_id
    )

    if not isinstance(result, dict) or not result.get("success"):

        raise RuntimeError(
            "Wallet capture needs recovery."
        )

    payment = payment_repository.transition_payment(
        payment_id,
        COMPLETED,
        "Biller success confirmed during payment recovery."
    )

    return {
        "success": True,
        "resolved": True,
        "payment": payment,
        "message": "Payment completed."
    }


def _refund_payment(payment_id):

    result = _release_and_fail(
        payment_id,
        "Biller failure confirmed during payment recovery.",
        FAILED
    )

    if not result["funds_released"]:

        raise RuntimeError(
            "Wallet refund needs recovery."
        )

    return {
        "success": True,
        "resolved": True,
        "payment": result["payment"],
        "message": "Payment refunded."
    }


def _record_unresolved(payment_id):

    recorded = payment_repository.record_unresolved_query(
        payment_id
    )

    if not recorded:

        raise RuntimeError(
            "Could not record the unresolved query."
        )

    payment = payment_repository.get_payment_by_id(
        payment_id
    )

    exhausted = payment["query_attempts"] >= 3

    if exhausted:

        logger.warning(
            "Payment %s requires manual investigation.",
            payment_id
        )

    return {
        "success": True,
        "resolved": False,
        "exhausted": exhausted,
        "payment": payment,
        "message": (
            "Query attempts exhausted. Funds remain held."
            if exhausted
            else "Payment remains unknown. Next query scheduled."
        )
    }


def _skip(payment, message):

    return {
        "success": True,
        "resolved": False,
        "skipped": True,
        "payment": payment,
        "message": message
    }


def _apply_confirmed_result(payment, result):

    payment_id = payment["id"]
    state = payment["state"]

    if result == "SUCCESS":

        if state == COMPLETED:

            return _skip(
                payment,
                "Payment is already completed."
            )

        if state not in {
            UNKNOWN,
            SENT_TO_BILLER
        }:

            raise RuntimeError(
                "Confirmed success conflicts with payment state."
            )

        hold_status = get_hold_status(payment_id)

        if hold_status not in {
            "ACTIVE",
            "CAPTURED"
        }:

            raise RuntimeError(
                "Confirmed success conflicts with wallet hold."
            )

        return _complete_payment(payment_id)

    if result == "FAILED":

        if state == REFUNDED:

            return _skip(
                payment,
                "Payment is already refunded."
            )

        if state not in {
            UNKNOWN,
            SENT_TO_BILLER,
            FAILED
        }:

            raise RuntimeError(
                "Confirmed failure conflicts with payment state."
            )

        hold_status = get_hold_status(payment_id)

        if hold_status not in {
            "ACTIVE",
            "RELEASED"
        }:

            raise RuntimeError(
                "Confirmed failure conflicts with wallet hold."
            )

        return _refund_payment(payment_id)

    raise ValueError(
        "Unsupported confirmed biller result."
    )


def recover_confirmed_payment(payment_id):

    """Recover wallet operations without contacting the biller."""

    with payment_repository.payment_processing_lock(payment_id):

        payment = payment_repository.get_payment_context(
            payment_id
        )

        if payment is None:

            raise ValueError("Payment not found.")

        confirmed = resolution_repository.get_confirmed_result(
            payment_id
        )

        if confirmed is None:

            return _skip(
                payment,
                "No confirmed biller result exists."
            )

        return _apply_confirmed_result(
            payment,
            confirmed["confirmed_biller_result"]
        )


def resolve_unknown_payment(payment_id):

    """Resolve UNKNOWN payments without resubmitting payment."""

    with payment_repository.payment_processing_lock(payment_id):

        payment = payment_repository.get_payment_context(
            payment_id
        )

        if payment is None:

            raise ValueError("Payment not found.")

        if payment["state"] != UNKNOWN:

            return _skip(
                payment,
                "Payment is not in UNKNOWN state."
            )

        confirmed = resolution_repository.get_confirmed_result(
            payment_id
        )

        if confirmed is not None:

            return _apply_confirmed_result(
                payment,
                confirmed["confirmed_biller_result"]
            )

        hold_status = get_hold_status(payment_id)

        recorded_result = get_recorded_callback_result(
            payment_id
        )

        if hold_status == "CAPTURED":

            if recorded_result == "FAILED":

                raise RuntimeError(
                    "Captured funds conflict with recorded biller failure."
                )

            if recorded_result == "SUCCESS":

                resolution_repository.record_confirmed_result(
                    payment_id,
                    "SUCCESS",
                    "CALLBACK"
                )

            return _complete_payment(payment_id)

        if hold_status != "ACTIVE":

            raise RuntimeError(
                "Unexpected wallet hold status requires investigation."
            )

        if recorded_result in {
            "SUCCESS",
            "FAILED"
        }:

            resolution_repository.record_confirmed_result(
                payment_id,
                recorded_result,
                "CALLBACK"
            )

            return _apply_confirmed_result(
                payment,
                recorded_result
            )

        if not payment_repository.is_unknown_query_due(
            payment_id
        ):

            return _skip(
                payment,
                "Payment query is not due."
            )

        try:

            adapter = create_biller_adapter(
                payment["biller_code"]
            )

            response = adapter.query_status(
                payment["reference"]
            )

        except Exception:

            logger.exception(
                "Status query failed for payment %s.",
                payment_id
            )

            return _record_unresolved(payment_id)

        status = str(
            getattr(response, "status", "UNKNOWN")
        ).strip().upper()

        if status in {
            "SUCCESS",
            "FAILED"
        }:

            resolution_repository.record_confirmed_result(
                payment_id,
                status,
                "STATUS_QUERY"
            )

            return _apply_confirmed_result(
                payment,
                status
            )

        return _record_unresolved(payment_id)