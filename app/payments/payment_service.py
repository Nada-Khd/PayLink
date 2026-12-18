import logging
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import wallet as wallet_module
from app.database import engine
from app.fees import calculate_agent_commission
from app.payments import payment_flow, payment_repository
from app.payments.duplicate_checks import (
    check_duplicate_payment,
    validate_idempotency_key,
)

logger = logging.getLogger(__name__)

CENT = Decimal("0.01")


def _money(value, field_name):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(
            f"{field_name} must be a valid amount."
        ) from error

    if not amount.is_finite():
        raise ValueError(f"{field_name} must be a finite amount.")

    if amount < 0:
        raise ValueError(f"{field_name} cannot be negative.")

    if amount != amount.quantize(CENT):
        raise ValueError(
            f"{field_name} cannot have more than two decimal places."
        )

    return amount


def _is_customer(payer_user_id):
    with engine.connect() as connection:
        customer = connection.execute(
            text("""
                SELECT id
                FROM dbo.users
                WHERE id = :user_id
                  AND role = 'CUSTOMER'
                  AND status = 'ACTIVE'
            """),
            {"user_id": payer_user_id},
        ).first()

    return customer is not None


def _is_active_agent(agent_id):
    with engine.connect() as connection:
        agent = connection.execute(
            text("""
                SELECT a.id
                FROM dbo.agents AS a
                INNER JOIN dbo.users AS u
                    ON u.id = a.user_id
                INNER JOIN dbo.wallets AS w
                    ON w.owner_user_id = u.id
                   AND w.wallet_type = 'AGENT'
                WHERE a.id = :agent_id
                  AND u.role = 'AGENT'
                  AND u.status = 'ACTIVE'
            """),
            {"agent_id": agent_id},
        ).first()

    return agent is not None


def create_payment(
    payer_user_id,
    inquiry_id,
    idempotency_key,
    agent_id=None,
    commission=Decimal("0.00"),
):
    """Create one payment from a valid, unexpired bill inquiry."""

    try:
        key = validate_idempotency_key(idempotency_key)

        # Preserve the existing argument for compatibility.
        # The actual commission is calculated by the server.
        _money(commission, "Commission")

        if not _is_customer(payer_user_id):
            return {
                "success": False,
                "message": "A valid customer account is required.",
            }

        duplicate = check_duplicate_payment(
            payer_user_id,
            key,
            inquiry_id,
        )

        if not duplicate["success"]:
            return {
                "success": False,
                "duplicate": True,
                "message": duplicate["message"],
                "payment": duplicate.get("payment"),
            }

        if duplicate["duplicate"]:
            return {
                "success": True,
                "duplicate": True,
                "message": duplicate["message"],
                "payment": duplicate["payment"],
            }

        inquiry = payment_repository.get_inquiry_for_payment(
            inquiry_id
        )

        if inquiry is None:
            return {
                "success": False,
                "message": "Bill inquiry not found.",
            }

        if inquiry["customer_id"] != payer_user_id:
            return {
                "success": False,
                "message": "This inquiry does not belong to this customer.",
            }

        if inquiry["inquiry_status"] != "OK":
            return {
                "success": False,
                "message": "Only successful inquiries can be paid.",
            }

        now = datetime.now(UTC).replace(tzinfo=None)

        if inquiry["expires_at"] <= now:
            return {
                "success": False,
                "message": "This bill inquiry has expired. Run a new inquiry.",
            }

        if not inquiry["biller_is_active"]:
            return {
                "success": False,
                "message": "The biller is currently disabled.",
            }

        amount = _money(inquiry["amount_due"], "Bill amount")
        fee = _money(inquiry["fee"], "Fee")
        total = _money(inquiry["total"], "Total")

        if total != amount + fee:
            return {
                "success": False,
                "message": "Inquiry total does not match amount plus fee.",
            }

        if not Decimal("5.00") <= amount <= Decimal("10000.00"):
            return {
                "success": False,
                "message": "A single payment must be between 5 and 10,000 EGP.",
            }

        if not (
            Decimal(str(inquiry["min_amount"]))
            <= amount
            <= Decimal(str(inquiry["max_amount"]))
        ):
            return {
                "success": False,
                "message": "Bill amount is outside this service's allowed range.",
            }

        if agent_id is not None:
            if not _is_active_agent(agent_id):
                return {
                    "success": False,
                    "message": "An active agent account and agent wallet are required.",
                }

            commission_amount = calculate_agent_commission(
                fee,
                agent_id,
            )
        else:
            commission_amount = Decimal("0.00")

        if commission_amount < 0 or commission_amount > fee:
            return {
                "success": False,
                "message": "Invalid agent commission.",
            }

        wallet_result = wallet_module.get_wallet_balance(
            payer_user_id
        )

        if (
            not isinstance(wallet_result, dict)
            or not wallet_result.get("success")
        ):
            message = (
                wallet_result.get(
                    "message",
                    "Wallet could not be loaded.",
                )
                if isinstance(wallet_result, dict)
                else "Wallet could not be loaded."
            )

            return {
                "success": False,
                "message": message,
            }

        try:
            payment = payment_repository.create_payment(
                payer_user_id=payer_user_id,
                wallet_id=wallet_result["wallet_id"],
                inquiry=inquiry,
                idempotency_key=key,
                agent_id=agent_id,
                commission=commission_amount,
            )

        except IntegrityError:
            existing = payment_repository.get_payment_by_idempotency(
                payer_user_id,
                key,
            )

            if existing is not None:
                if existing["inquiry_id"] == inquiry_id:
                    return {
                        "success": True,
                        "duplicate": True,
                        "message": "The original payment request was returned.",
                        "payment": existing,
                    }

                return {
                    "success": False,
                    "duplicate": True,
                    "message": "This idempotency key was used by another payment.",
                    "payment": existing,
                }

            with engine.connect() as connection:
                existing_inquiry = connection.execute(
                    text("""
                        SELECT id FROM dbo.payments
                        WHERE inquiry_id = :inquiry_id
                          AND payer_user_id = :payer_user_id
                    """),
                    {"inquiry_id": inquiry_id, "payer_user_id": payer_user_id},
                ).scalar_one_or_none()
            if existing_inquiry is not None:
                return {
                    "success": False,
                    "duplicate": True,
                    "message": "This inquiry already has a payment. Run a new inquiry.",
                }
            raise

        # Fraud rejection must not be treated as a created payment.
        if payment.get("fraud_rejected"):
            return {
                "success": False,
                "duplicate": False,
                "fraud_rejected": True,
                "message": payment["message"],
            }

        return {
            "success": True,
            "duplicate": False,
            "message": "Payment created. It is ready for processing.",
            "payment": payment,
        }

    except (ValueError, KeyError) as error:
        return {
            "success": False,
            "message": str(error),
        }

    except Exception:
        logger.exception("Could not create PayLink payment.")

        return {
            "success": False,
            "message": (
                "Payment could not be created because of an internal error."
            ),
        }


def pay_inquiry(
    payer_user_id,
    inquiry_id,
    idempotency_key,
    agent_id=None,
    commission=Decimal("0.00"),
):
    created = create_payment(
        payer_user_id=payer_user_id,
        inquiry_id=inquiry_id,
        idempotency_key=idempotency_key,
        agent_id=agent_id,
        commission=commission,
    )

    if not created.get("success"):
        return created

    payment = created.get("payment")

    if payment is None:
        return {
            "success": False,
            "message": "Payment record was not returned.",
        }

    # Only the request that created the payment
    # is allowed to start processing it.
    if created.get("duplicate", False):
        existing = payment_repository.get_payment_by_id(
            payment["id"]
        )

        if existing is None:
            return {
                "success": False,
                "message": "Existing payment could not be loaded.",
            }

        return {
            "success": True,
            "duplicate": True,
            "payment": existing,
            "message": (
                f"Existing payment is in state "
                f"{existing['state']}."
            ),
        }

    if payment["state"] != "INITIATED":
        return {
            "success": True,
            "duplicate": True,
            "payment": payment,
            "message": f"Payment is already in state {payment['state']}.",
        }

    processed = payment_flow.process_payment(
        payment["id"]
    )

    processed["duplicate"] = False

    return processed


def get_payment(payment_id):
    payment = payment_repository.get_payment_by_id(payment_id)

    if payment is None:
        return {
            "success": False,
            "message": "Payment not found.",
        }

    return {
        "success": True,
        "payment": payment,
    }


def get_payment_by_reference(reference):
    payment = payment_repository.get_payment_by_reference(
        reference
    )

    if payment is None:
        return {
            "success": False,
            "message": "Payment not found.",
        }

    return {
        "success": True,
        "payment": payment,
    }


def handle_topupnet_callback(
    external_reference,
    client_reference,
    status,
    payload=None,
):
    return payment_flow.handle_topupnet_callback(
        external_reference=external_reference,
        client_reference=client_reference,
        status=status,
        payload=payload,
    )
