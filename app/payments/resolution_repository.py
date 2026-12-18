from sqlalchemy import text

from app.database import engine

VALID_RESULTS = frozenset({
    "SUCCESS",
    "FAILED"
})

VALID_SOURCES = frozenset({
    "PAYMENT_RESPONSE",
    "CALLBACK",
    "STATUS_QUERY",
    "SETTLEMENT"
})


def get_confirmed_result(payment_id):
    """Retrieve the stored biller outcome."""

    query = text("""
        SELECT
            id AS payment_id,
            confirmed_biller_result,
            biller_result_confirmed_at,
            biller_result_source
        FROM dbo.payments
        WHERE id = :payment_id
    """)

    with engine.connect() as connection:

        row = connection.execute(
            query,
            {"payment_id": payment_id}
        ).mappings().first()

    if row is None:
        raise ValueError("Payment not found.")

    if row["confirmed_biller_result"] is None:
        return None

    return dict(row)


def record_confirmed_result(payment_id, result, source):
    """Persist a confirmed outcome without overwriting it."""

    result = str(result).strip().upper()
    source = str(source).strip().upper()

    if result not in VALID_RESULTS:
        raise ValueError(
            "Biller result must be SUCCESS or FAILED."
        )

    if source not in VALID_SOURCES:
        raise ValueError(
            "Invalid biller result source."
        )

    with engine.begin() as connection:

        payment = connection.execute(
            text("""
                SELECT
                    id,
                    state,
                    confirmed_biller_result,
                    biller_result_confirmed_at,
                    biller_result_source
                FROM dbo.payments
                    WITH (UPDLOCK, HOLDLOCK)
                WHERE id = :payment_id
            """),
            {"payment_id": payment_id}
        ).mappings().first()

        if payment is None:
            raise ValueError("Payment not found.")

        existing_result = payment[
            "confirmed_biller_result"
        ]

        if existing_result is not None:

            if existing_result != result:
                raise ValueError(
                    "Conflicting confirmed biller result."
                )

            return {
                "success": True,
                "duplicate": True,
                "payment_id": payment_id,
                "result": existing_result,
                "source": payment[
                    "biller_result_source"
                ],
                "confirmed_at": payment[
                    "biller_result_confirmed_at"
                ]
            }

        if payment["state"] not in {
            "SENT_TO_BILLER",
            "UNKNOWN"
        }:
            raise ValueError(
                "Payment is not ready for biller resolution."
            )

        stored = connection.execute(
            text("""
                UPDATE dbo.payments
                SET confirmed_biller_result = :result,
                    biller_result_confirmed_at =
                        SYSUTCDATETIME(),
                    biller_result_source = :source,
                    updated_at = SYSUTCDATETIME()
                OUTPUT
                    INSERTED.confirmed_biller_result,
                    INSERTED.biller_result_confirmed_at,
                    INSERTED.biller_result_source
                WHERE id = :payment_id
            """),
            {
                "payment_id": payment_id,
                "result": result,
                "source": source
            }
        ).mappings().one()

        return {
            "success": True,
            "duplicate": False,
            "payment_id": payment_id,
            "result": stored[
                "confirmed_biller_result"
            ],
            "source": stored[
                "biller_result_source"
            ],
            "confirmed_at": stored[
                "biller_result_confirmed_at"
            ]
        }


def get_pending_resolutions(limit=50):
    """Return confirmed payments needing wallet recovery."""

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
            p.confirmed_biller_result,
            p.biller_result_confirmed_at,
            p.biller_result_source,
            h.status AS hold_status
        FROM dbo.payments AS p
        INNER JOIN dbo.payment_holds AS h
            ON h.payment_id = p.id
        WHERE
            (
                p.confirmed_biller_result = 'SUCCESS'
                AND p.state IN (
                    'SENT_TO_BILLER',
                    'UNKNOWN'
                )
                AND h.status IN (
                    'ACTIVE',
                    'CAPTURED'
                )
            )
            OR
            (
                p.confirmed_biller_result = 'FAILED'
                AND p.state IN (
                    'SENT_TO_BILLER',
                    'UNKNOWN',
                    'FAILED'
                )
                AND h.status IN (
                    'ACTIVE',
                    'RELEASED'
                )
            )
        ORDER BY
            p.biller_result_confirmed_at ASC,
            p.id ASC
    """)

    with engine.connect() as connection:

        rows = connection.execute(
            query,
            {"limit": limit}
        ).mappings().all()

    return [dict(row) for row in rows]