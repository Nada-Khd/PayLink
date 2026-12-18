from sqlalchemy import text

from app.database import engine


def _validate_wait(wait_seconds):

    if (
        not isinstance(wait_seconds, int)
        or isinstance(wait_seconds, bool)
        or not 30 <= wait_seconds <= 86400
    ):
        raise ValueError(
            "Wait time must be between 30 and 86400 seconds."
        )


def get_stale_sent_payments(wait_seconds=60, limit=50):

    """Find payments that have not received a biller outcome."""

    _validate_wait(wait_seconds)

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or not 1 <= limit <= 200
    ):
        raise ValueError(
            "Limit must be an integer between 1 and 200."
        )

    query = text("""
        SELECT TOP (:limit)
            p.id AS payment_id,
            p.reference,
            p.state,
            p.updated_at,
            b.code AS biller_code
        FROM dbo.payments AS p
        INNER JOIN dbo.biller_services AS s
            ON s.id = p.service_id
        INNER JOIN dbo.billers AS b
            ON b.id = s.biller_id
        INNER JOIN dbo.payment_holds AS h
            ON h.payment_id = p.id
        WHERE p.state = 'SENT_TO_BILLER'
          AND p.confirmed_biller_result IS NULL
          AND h.status = 'ACTIVE'
          AND p.updated_at <= DATEADD(
              SECOND,
              -:wait_seconds,
              SYSUTCDATETIME()
          )
        ORDER BY p.updated_at ASC, p.id ASC
    """)

    with engine.connect() as connection:

        rows = connection.execute(
            query,
            {
                "wait_seconds": wait_seconds,
                "limit": limit
            }
        ).mappings().all()

    return [dict(row) for row in rows]


def is_sent_payment_stale(payment_id, wait_seconds=60):

    """Recheck eligibility after acquiring the payment lock."""

    _validate_wait(wait_seconds)

    query = text("""
        SELECT p.id
        FROM dbo.payments AS p
        INNER JOIN dbo.payment_holds AS h
            ON h.payment_id = p.id
        WHERE p.id = :payment_id
          AND p.state = 'SENT_TO_BILLER'
          AND p.confirmed_biller_result IS NULL
          AND h.status = 'ACTIVE'
          AND p.updated_at <= DATEADD(
              SECOND,
              -:wait_seconds,
              SYSUTCDATETIME()
          )
    """)

    with engine.connect() as connection:

        row = connection.execute(
            query,
            {
                "payment_id": payment_id,
                "wait_seconds": wait_seconds
            }
        ).first()

    return row is not None