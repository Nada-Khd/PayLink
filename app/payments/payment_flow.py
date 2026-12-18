import json
from decimal import Decimal

from app import wallet as wallet_module
from app.billers.factory import create_biller_adapter
from app.payments import (
    payment_repository,
    resolution_repository,
)
from app.payments.payment_state import (
    COMPLETED,
    FAILED,
    FUNDS_HELD,
    REFUNDED,
    REJECTED,
    SENT_TO_BILLER,
    UNKNOWN,
)


def _get_account_value(input_values):
    """Find the account/meter/phone value stored in the bill inquiry."""

    if isinstance(input_values, str):
        try:
            input_values = json.loads(input_values)
        except json.JSONDecodeError as error:
            raise ValueError(
                "Inquiry input_values is not valid JSON."
            ) from error

    if not isinstance(input_values, dict) or not input_values:
        raise ValueError(
            "The inquiry does not contain account input values."
        )

    preferred_names = (
        "account_number",
        "meter_number",
        "phone_number",
        "phone",
        "account",
        "meter"
    )

    lowered = {
        str(key).lower(): value
        for key, value in input_values.items()
    }

    for name in preferred_names:
        value = lowered.get(name)

        if value is not None and str(value).strip():
            return str(value).strip()

    for value in input_values.values():
        if value is not None and str(value).strip():
            return str(value).strip()

    raise ValueError(
        "No account number or phone number was supplied."
    )


def _wallet_action_result(result, action_name):

    if not isinstance(result, dict) or not result.get("success"):

        message = (
            result.get("message", "Wallet operation failed.")
            if isinstance(result, dict)
            else "Wallet operation failed."
        )

        return False, f"{action_name}: {message}"

    return True, result.get(
        "message",
        f"{action_name} succeeded."
    )


def _release_and_fail(payment_id, reason, target_state=FAILED):

    updated = payment_repository.transition_payment(
        payment_id,
        target_state,
        reason
    )

    release_result = wallet_module.release_funds(payment_id)

    released, release_message = _wallet_action_result(
        release_result,
        "Release funds"
    )

    final_reason = reason

    if released:

        if target_state == FAILED:

            updated = payment_repository.transition_payment(
                payment_id,
                REFUNDED,
                "Customer funds released successfully."
            )

    else:

        final_reason = f"{reason}. WARNING: {release_message}"

    return {
        "success": True,
        "payment": updated,
        "message": final_reason,
        "funds_released": released
    }


def process_payment(payment_id):
    """Serialize initial processing with callbacks and recovery."""

    with payment_repository.payment_processing_lock(payment_id):
        return _process_payment_locked(payment_id)


def _process_payment_locked(payment_id):
    """Run a previously created INITIATED payment through its biller."""

    payment = payment_repository.get_payment_context(payment_id)

    if payment is None:
        return {
            "success": False,
            "message": "Payment not found."
        }

    if payment["state"] != "INITIATED":
        return {
            "success": True,
            "duplicate": True,
            "payment": payment,
            "message": (
                f"Payment is already in state {payment['state']}."
            )
        }

    if not payment.get("biller_is_active"):

        updated = payment_repository.transition_payment(
            payment_id,
            REJECTED,
            "The biller is disabled."
        )

        return {
            "success": False,
            "payment": updated,
            "message": "The biller is disabled."
        }

    hold_result = wallet_module.hold_funds(payment_id)

    held, hold_message = _wallet_action_result(
        hold_result,
        "Hold funds"
    )

    if not held:

        target = (
            REJECTED
            if "insufficient" in hold_message.lower()
            else FAILED
        )

        updated = payment_repository.transition_payment(
            payment_id,
            target,
            hold_message
        )

        return {
            "success": False,
            "payment": updated,
            "message": hold_message
        }

    payment_repository.transition_payment(
        payment_id,
        FUNDS_HELD,
        "Customer funds held successfully."
    )

    payment_repository.transition_payment(
        payment_id,
        SENT_TO_BILLER,
        "Payment request is being sent to the biller."
    )

    payment = payment_repository.get_payment_context(payment_id)

    try:

        account_value = _get_account_value(
            payment.get("input_values")
        )

        adapter = create_biller_adapter(
            payment["biller_code"]
        )

    except (ValueError, KeyError) as error:

        return _release_and_fail(
            payment_id,
            str(error),
            FAILED
        )

    try:

        response = adapter.pay(
            account_value,
            Decimal(str(payment["amount"])),
            payment["reference"],
            phone_number=account_value
        )

        status = str(
            getattr(response, "status", "UNKNOWN")
        ).upper()

        message = str(
            getattr(
                response,
                "message",
                "Biller returned no message."
            )
        )

    except Exception as error:  # noqa: BLE001

        updated = payment_repository.mark_payment_unknown(
            payment_id,
            f"Biller communication error; confirmation is required: {error}"
        )

        return {
            "success": True,
            "payment": updated,
            "message": "Payment status is unknown. Funds remain held."
        }

    if status == "SUCCESS":

        resolution_repository.record_confirmed_result(
            payment_id,
            "SUCCESS",
            "PAYMENT_RESPONSE"
        )

        capture_result = wallet_module.capture_held_funds(
            payment_id
        )

        captured, capture_message = _wallet_action_result(
            capture_result,
            "Capture funds"
        )

        if not captured:

            updated = payment_repository.mark_payment_unknown(
                payment_id,
                "Biller reported success, but wallet capture needs recovery: "
                + capture_message
            )

            return {
                "success": True,
                "payment": updated,
                "message": "Biller succeeded; wallet capture needs recovery."
            }

        updated = payment_repository.transition_payment(
            payment_id,
            COMPLETED,
            message
        )

        return {
            "success": True,
            "payment": updated,
            "message": message
        }

    if status in {"FAILED", "REJECTED"}:

        resolution_repository.record_confirmed_result(
            payment_id,
            "FAILED",
            "PAYMENT_RESPONSE"
        )

        return _release_and_fail(
            payment_id,
            message,
            FAILED
        )

    if status in {"PENDING", "ACCEPTED", "PROCESSING"}:

        return {
            "success": True,
            "payment": payment_repository.get_payment_by_id(
                payment_id
            ),
            "message": (
                "Biller accepted the request. Waiting for its callback."
            )
        }

    updated = payment_repository.mark_payment_unknown(
        payment_id,
        message or "Biller returned an unrecognized status."
    )

    return {
        "success": True,
        "payment": updated,
        "message": "Payment status is unknown. Funds remain held."
    }


def handle_topupnet_callback(
    external_reference,
    client_reference,
    status,
    payload=None
):
    """Process callbacks safely and recover interrupted resolutions."""

    if not client_reference:

        raise ValueError(
            "Callback client_reference is required."
        )

    if not external_reference:

        raise ValueError(
            "Callback external_reference is required."
        )

    payment = payment_repository.get_payment_by_reference(
        client_reference
    )

    if payment is None:

        raise ValueError(
            "No PayLink payment matches this callback reference."
        )

    payment_id = payment["id"]

    callback_status = str(status).strip().upper()

    if callback_status in {"SUCCESS", "COMPLETED", "PAID"}:

        callback_result = "SUCCESS"

    elif callback_status in {"FAILED", "REJECTED", "DECLINED"}:

        callback_result = "FAILED"

    else:

        raise ValueError(
            "Callback status must indicate SUCCESS or FAILED."
        )

    with payment_repository.payment_processing_lock(payment_id):

        context = payment_repository.get_payment_context(
            payment_id
        )

        if context is None or context["biller_code"] != "TOPUPNET":

            raise ValueError(
                "Payment does not belong to TopUpNet."
            )

        stored = payment_repository.record_callback(
            payment_id=payment_id,
            biller_id=context["biller_id"],
            external_reference=str(external_reference),
            result=callback_result,
            payload=payload or {}
        )

        if stored.get("conflict"):

            raise ValueError(
                "Conflicting callback reference or result."
            )

        duplicate = stored["duplicate"]

        current_state = context["state"]

        if current_state in {
            COMPLETED,
            REJECTED,
            REFUNDED
        }:

            return {
                "success": True,
                "duplicate": duplicate,
                "ignored": True,
                "payment": context,
                "message": (
                    f"Payment is already in final state {current_state}."
                )
            }

        if current_state == FAILED:

            if callback_result == "SUCCESS":

                return {
                    "success": True,
                    "duplicate": duplicate,
                    "ignored": True,
                    "payment": context,
                    "message": (
                        "Success callback ignored for failed payment."
                    )
                }

            result = _release_and_fail(
                payment_id,
                context.get("failure_reason")
                or "TopUpNet callback reported failure.",
                FAILED
            )

            if not result["funds_released"]:

                raise RuntimeError(
                    "Wallet refund needs recovery."
                )

            result["duplicate"] = duplicate
            result["recovered"] = True

            return result

        if current_state not in {
            SENT_TO_BILLER,
            UNKNOWN
        }:

            raise ValueError(
                "Payment is not ready for callback resolution."
            )

        resolution_repository.record_confirmed_result(
            payment_id,
            callback_result,
            "CALLBACK"
        )

        if callback_result == "SUCCESS":

            capture_result = wallet_module.capture_held_funds(
                payment_id
            )

            captured, _capture_message = _wallet_action_result(
                capture_result,
                "Capture funds"
            )

            if not captured:

                payment_repository.mark_payment_unknown(
                    payment_id,
                    "TopUpNet confirmed success; wallet capture needs recovery."
                )

                raise RuntimeError("Wallet capture needs recovery.")

            updated = payment_repository.transition_payment(
                payment_id,
                COMPLETED,
                "TopUpNet callback confirmed success."
            )

            return {
                "success": True,
                "duplicate": duplicate,
                "recovered": duplicate,
                "payment": updated,
                "message": "Payment completed."
            }

        result = _release_and_fail(
            payment_id,
            "TopUpNet callback reported failure.",
            FAILED
        )

        if not result["funds_released"]:

            raise RuntimeError(
                "Wallet refund needs recovery."
            )

        result["duplicate"] = duplicate
        result["recovered"] = duplicate

        return result
