from datetime import datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import text

ACTIVE_PAYMENT_STATES = (
    "INITIATED",
    "FUNDS_HELD",
    "SENT_TO_BILLER",
    "UNKNOWN",
    "COMPLETED",
)


def get_fraud_settings(connection):
    result = connection.execute(text("""
        SELECT TOP 1
            basic_daily_limit,
            verified_daily_limit,
            velocity_max_payments,
            velocity_window_seconds,
            block_duration_minutes
        FROM dbo.fraud_settings
        ORDER BY id
    """)).mappings().first()

    if result is None:
        raise RuntimeError("Fraud settings have not been configured.")

    return result


def get_user_profile(connection, user_id):
    return connection.execute(text("""
        SELECT
            id,
            verification_level,
            status,
            blocked_until,
            block_reason
        FROM dbo.users WITH (UPDLOCK, HOLDLOCK)
        WHERE id = :user_id
    """), {"user_id": user_id}).mappings().first()


def get_daily_payment_total(connection, user_id, now):
    day_start = datetime.combine(now.date(), time.min)
    day_end = day_start + timedelta(days=1)

    result = connection.execute(text("""
        SELECT COALESCE(SUM(total), 0)
        FROM dbo.payments
        WHERE payer_user_id = :user_id
          AND state IN (
              'INITIATED',
              'FUNDS_HELD',
              'SENT_TO_BILLER',
              'UNKNOWN',
              'COMPLETED'
          )
          AND created_at >= :day_start
          AND created_at < :day_end
    """), {
        "user_id": user_id,
        "day_start": day_start,
        "day_end": day_end,
    }).scalar_one()

    return Decimal(str(result))


def get_recent_payment_count(connection, user_id, now, window_seconds):
    result = connection.execute(text("""
        SELECT COUNT(*)
        FROM dbo.payments
        WHERE payer_user_id = :user_id
          AND state IN (
              'INITIATED',
              'FUNDS_HELD',
              'SENT_TO_BILLER',
              'UNKNOWN',
              'COMPLETED'
          )
          AND created_at >= DATEADD(
              SECOND,
              -:window_seconds,
              :now
          )
          AND created_at <= :now
    """), {
        "user_id": user_id,
        "window_seconds": window_seconds,
        "now": now,
    }).scalar_one()

    return int(result)


def block_user(connection, user_id, now, duration_minutes, reason):
    connection.execute(text("""
        UPDATE dbo.users
        SET blocked_until = DATEADD(
                MINUTE,
                :duration_minutes,
                :now
            ),
            block_reason = :reason
        WHERE id = :user_id
    """), {
        "user_id": user_id,
        "now": now,
        "duration_minutes": duration_minutes,
        "reason": reason,
    })
