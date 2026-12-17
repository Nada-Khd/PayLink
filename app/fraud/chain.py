from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from app.fraud.rules import (
    block_user,
    get_daily_payment_total,
    get_fraud_settings,
    get_recent_payment_count,
    get_user_profile,
)


class FraudCheck:
    def __init__(self, next_check=None):
        self.next_check = next_check

    def set_next(self, next_check):
        self.next_check = next_check
        return next_check

    def check(self, connection, user_id, payment_total, now):
        raise NotImplementedError

    def continue_check(self, connection, user_id, payment_total, now):
        if self.next_check is None:
            return {"allowed": True, "reason": None}

        return self.next_check.check(
            connection, user_id, payment_total, now
        )


class BlockedAccountCheck(FraudCheck):
    def check(self, connection, user_id, payment_total, now):
        user = get_user_profile(connection, user_id)

        if user is None:
            return {"allowed": False, "reason": "USER_NOT_FOUND"}

        if user["status"] != "ACTIVE":
            return {"allowed": False, "reason": "ACCOUNT_INACTIVE"}

        if user["blocked_until"] is not None and user["blocked_until"] > now:
            return {
                "allowed": False,
                "reason": user["block_reason"] or "ACCOUNT_BLOCKED",
            }

        return self.continue_check(
            connection, user_id, payment_total, now
        )


class DailyLimitCheck(FraudCheck):
    def check(self, connection, user_id, payment_total, now):
        user = get_user_profile(connection, user_id)
        settings = get_fraud_settings(connection)

        if user["verification_level"] == "VERIFIED":
            daily_limit = Decimal(str(settings["verified_daily_limit"]))
        else:
            daily_limit = Decimal(str(settings["basic_daily_limit"]))

        current_total = get_daily_payment_total(
            connection, user_id, now
        )

        if current_total + payment_total > daily_limit:
            return {
                "allowed": False,
                "reason": "DAILY_LIMIT_EXCEEDED",
            }

        return self.continue_check(
            connection, user_id, payment_total, now
        )


class PaymentVelocityCheck(FraudCheck):
    def check(self, connection, user_id, payment_total, now):
        settings = get_fraud_settings(connection)

        recent_count = get_recent_payment_count(
            connection,
            user_id,
            now,
            settings["velocity_window_seconds"],
        )

        if recent_count >= settings["velocity_max_payments"]:
            block_user(
                connection,
                user_id,
                now,
                settings["block_duration_minutes"],
                "PAYMENT_VELOCITY_EXCEEDED",
            )

            return {
                "allowed": False,
                "reason": "PAYMENT_VELOCITY_EXCEEDED",
            }

        return self.continue_check(
            connection, user_id, payment_total, now
        )


def build_fraud_chain():
    blocked_check = BlockedAccountCheck()
    daily_check = DailyLimitCheck()
    velocity_check = PaymentVelocityCheck()

    blocked_check.set_next(daily_check).set_next(velocity_check)

    return blocked_check


def check_payment_fraud(
    connection,
    user_id,
    payment_total,
    now=None,
):
    if now is None:
        now = datetime.now(UTC).replace(tzinfo=None)
    elif now.tzinfo is not None:
        now = now.astimezone(UTC).replace(tzinfo=None)

    try:
        payment_total = Decimal(str(payment_total))
    except (InvalidOperation, ValueError, TypeError):
        return {"allowed": False, "reason": "INVALID_PAYMENT_TOTAL"}

    if not payment_total.is_finite() or payment_total <= 0:
        return {"allowed": False, "reason": "INVALID_PAYMENT_TOTAL"}
    chain = build_fraud_chain()

    return chain.check(
        connection,
        user_id,
        payment_total,
        now,
    )
