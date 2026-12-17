import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from app.events.outbox_repository import enqueue_event
from app.fraud.chain import check_payment_fraud
from sqlalchemy import text

from app.database import engine
from app.payments.payment_state import (
    INITIATED,
    UNKNOWN,
    validate_transition,
)

IDEMPOTENCY_HOURS = 24
NOTIFIABLE_STATES = frozenset({
    "COMPLETED", "FAILED", "REJECTED", "UNKNOWN", "REFUNDED",
})


def _enqueue_notification(connection, event_id, state):
    if (
        state in NOTIFIABLE_STATES
        and os.getenv("PAYLINK_NOTIFICATIONS_ENABLED", "false").strip().lower()
        == "true"
    ):
        enqueue_event(connection, event_id, "NOTIFICATIONS")


def _row_to_dict(row):
    return dict(row) if row is not None else None


def get_payment_by_id(payment_id):
    query = text("""
        SELECT *
        FROM dbo.payments
        WHERE id = :payment_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query, {"payment_id": payment_id}
        ).mappings().first()

    return _row_to_dict(row)


def get_payment_by_reference(reference):
    query = text("""
        SELECT *
        FROM dbo.payments
        WHERE reference = :reference
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query, {"reference": reference}
        ).mappings().first()

    return _row_to_dict(row)


def get_payment_by_idempotency(payer_user_id, idempotency_key):
    query = text("""
        SELECT *
        FROM dbo.payments
        WHERE payer_user_id = :payer_user_id
          AND idempotency_key = :idempotency_key
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {
                "payer_user_id": payer_user_id,
                "idempotency_key": idempotency_key
            }
        ).mappings().first()

    return _row_to_dict(row)


def get_inquiry_for_payment(inquiry_id):
    """Return inquiry details and the biller/service that owns it."""

    query = text("""
        SELECT
            i.id AS inquiry_id,
            i.customer_id,
            i.service_id,
            i.input_values,
            i.amount_due,
            i.fee,
            i.total,
            i.status AS inquiry_status,
            i.expires_at,
            s.biller_id,
            s.code AS service_code,
            s.name AS service_name,
            s.min_amount,
            s.max_amount,
            b.code AS biller_code,
            b.name AS biller_name,
            b.protocol AS biller_protocol,
            b.timeout_seconds,
            b.is_active AS biller_is_active
        FROM dbo.bill_inquiries AS i
        INNER JOIN dbo.biller_services AS s
            ON s.id = i.service_id
        INNER JOIN dbo.billers AS b
            ON b.id = s.biller_id
        WHERE i.id = :inquiry_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query, {"inquiry_id": inquiry_id}
        ).mappings().first()

    return _row_to_dict(row)


def get_payment_context(payment_id):
    """Return payment plus inquiry inputs and biller integration details."""

    query = text("""
        SELECT
            p.*,
            i.input_values,
            i.expires_at AS inquiry_expires_at,
            i.status AS inquiry_status,
            s.code AS service_code,
            s.name AS service_name,
            s.biller_id,
            b.code AS biller_code,
            b.name AS biller_name,
            b.protocol AS biller_protocol,
            b.timeout_seconds,
            b.is_active AS biller_is_active
        FROM dbo.payments AS p
        INNER JOIN dbo.biller_services AS s
            ON s.id = p.service_id
        INNER JOIN dbo.billers AS b
            ON b.id = s.biller_id
        LEFT JOIN dbo.bill_inquiries AS i
            ON i.id = p.inquiry_id
        WHERE p.id = :payment_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query, {"payment_id": payment_id}
        ).mappings().first()

    return _row_to_dict(row)



def create_payment(
    payer_user_id,
    wallet_id,
    inquiry,
    idempotency_key,
    agent_id=None,
    commission=Decimal("0.00")
):
    """Insert a payment in INITIATED state and its first state event."""

    reference = "PAY-" + uuid4().hex.upper()

    now = datetime.utcnow()  # noqa: DTZ003
    expires_at = now + timedelta(hours=IDEMPOTENCY_HOURS)

    query = text("""
        INSERT INTO dbo.payments (
            reference,
            idempotency_key,
            idempotency_expires_at,
            payer_user_id,
            agent_id,
            wallet_id,
            service_id,
            inquiry_id,
            amount,
            fee,
            total,
            commission,
            state,
            query_attempts,
            created_at,
            updated_at
        )
        OUTPUT INSERTED.id
        VALUES (
            :reference,
            :idempotency_key,
            :idempotency_expires_at,
            :payer_user_id,
            :agent_id,
            :wallet_id,
            :service_id,
            :inquiry_id,
            :amount,
            :fee,
            :total,
            :commission,
            :state,
            0,
            SYSUTCDATETIME(),
            SYSUTCDATETIME()
        )
    """)

    with engine.begin() as connection:
        fraud_result = check_payment_fraud(
            connection,
            payer_user_id,
            Decimal(str(inquiry["total"])),
        )

        if not fraud_result["allowed"]:
            return {
                "success": False,
                "fraud_rejected": True,
                "message": fraud_result["reason"],
            }

        payment_id = connection.execute(
            query,
            {
                "reference": reference,
                "idempotency_key": idempotency_key,
                "idempotency_expires_at": expires_at,
                "payer_user_id": payer_user_id,
                "agent_id": agent_id,
                "wallet_id": wallet_id,
                "service_id": inquiry["service_id"],
                "inquiry_id": inquiry["inquiry_id"],
                "amount": Decimal(str(inquiry["amount_due"])),
                "fee": Decimal(str(inquiry["fee"])),
                "total": Decimal(str(inquiry["total"])),
                "commission": Decimal(str(commission)),
                "state": INITIATED
            }
        ).scalar_one()

        event_query = text("""
            INSERT INTO dbo.payment_events (
                payment_id,
                from_state,
                to_state,
                reason,
                created_at
            )
            VALUES (
                :payment_id,
                NULL,
                :to_state,
                'Payment request created',
                SYSUTCDATETIME()
            )
        """)

        connection.execute(
            event_query,
            {
                "payment_id": payment_id,
                "to_state": INITIATED
            }
        )

    return get_payment_by_id(payment_id)



def transition_payment(payment_id, new_state, reason=None):
    """Atomically validate, update, and log a payment state transition."""

    from app.payments.payment_state import normalize_state

    new_state = normalize_state(new_state)

    with engine.begin() as connection:
        select_query = text("""
            SELECT id, state
            FROM dbo.payments WITH (UPDLOCK, HOLDLOCK)
            WHERE id = :payment_id
        """)

        current = connection.execute(
            select_query,
            {"payment_id": payment_id}
        ).mappings().first()

        if current is None:
            raise ValueError("Payment not found.")

        old_state = current["state"]

        # Repeated transitions to the same state
        # must not create additional events.
        if old_state != new_state:
            validate_transition(old_state, new_state)

            update_query = text("""
                UPDATE dbo.payments
                SET state = :new_state,
                    failure_reason = CASE
                        WHEN :new_state IN ('FAILED', 'REJECTED')
                            THEN :reason
                        WHEN :new_state = 'COMPLETED'
                            THEN NULL
                        ELSE failure_reason
                    END,
                    next_query_at = CASE
                        WHEN :new_state = 'UNKNOWN'
                            THEN next_query_at
                        ELSE NULL
                    END,
                    updated_at = SYSUTCDATETIME()
                WHERE id = :payment_id
            """)

            connection.execute(
                update_query,
                {
                    "payment_id": payment_id,
                    "new_state": new_state,
                    "reason": reason
                }
            )

            event_query = text("""
                INSERT INTO dbo.payment_events (
                    payment_id,
                    from_state,
                    to_state,
                    reason,
                    created_at
                )
                OUTPUT INSERTED.id
                VALUES (
                    :payment_id,
                    :from_state,
                    :to_state,
                    :reason,
                    SYSUTCDATETIME()
                )
            """)

            event_id = connection.execute(
                event_query,
                {
                    "payment_id": payment_id,
                    "from_state": old_state,
                    "to_state": new_state,
                    "reason": reason
                }
            ).scalar_one()

            _enqueue_notification(connection, event_id, new_state)

    return get_payment_by_id(payment_id)

def mark_payment_unknown(payment_id, reason):
    """Move an uncertain biller result to UNKNOWN and schedule its next query."""

    from app.payments.payment_state import normalize_state

    delay_by_attempt = {
        0: 1,
        1: 5,
        2: 15
    }

    with engine.begin() as connection:
        select_query = text("""
            SELECT id, state, query_attempts
            FROM dbo.payments WITH (UPDLOCK, HOLDLOCK)
            WHERE id = :payment_id
        """)

        payment = connection.execute(
            select_query,
            {"payment_id": payment_id}
        ).mappings().first()

        if payment is None:
            raise ValueError("Payment not found.")

        old_state = normalize_state(payment["state"])

        if old_state != UNKNOWN:
            validate_transition(old_state, UNKNOWN)

        attempts = int(payment["query_attempts"])
        delay = delay_by_attempt.get(attempts)

        if delay is None:
            next_query_at = None
        else:
            next_query_at = datetime.utcnow() + timedelta(minutes=delay)  # noqa: DTZ003

        connection.execute(
            text("""
                UPDATE dbo.payments
                SET state = 'UNKNOWN',
                    failure_reason = :reason,
                    next_query_at = :next_query_at,
                    updated_at = SYSUTCDATETIME()
                WHERE id = :payment_id
            """),
            {
                "payment_id": payment_id,
                "reason": reason,
                "next_query_at": next_query_at
            }
        )

        if old_state != UNKNOWN:
            event_id = connection.execute(
                text("""
                    INSERT INTO dbo.payment_events (
                        payment_id,
                        from_state,
                        to_state,
                        reason,
                        created_at
                    )
                    OUTPUT INSERTED.id
                    VALUES (
                        :payment_id,
                        :from_state,
                        'UNKNOWN',
                        :reason,
                        SYSUTCDATETIME()
                    )
                """),
                {
                    "payment_id": payment_id,
                    "from_state": old_state,
                    "reason": reason
                }
            ).scalar_one()

            _enqueue_notification(connection, event_id, UNKNOWN)

    return get_payment_by_id(payment_id)


def record_unresolved_query(payment_id):
    """Record an inconclusive query and atomically schedule the next one."""

    query = text("""
        UPDATE dbo.payments
        SET query_attempts = query_attempts + 1,
            next_query_at = CASE
                WHEN query_attempts = 0
                    THEN DATEADD(MINUTE, 5, SYSUTCDATETIME())
                WHEN query_attempts = 1
                    THEN DATEADD(MINUTE, 15, SYSUTCDATETIME())
                ELSE NULL
            END,
            updated_at = SYSUTCDATETIME()
        WHERE id = :payment_id
          AND state = 'UNKNOWN'
          AND query_attempts < 3
          AND next_query_at IS NOT NULL
          AND next_query_at <= SYSUTCDATETIME()
    """)

    with engine.begin() as connection:
        result = connection.execute(
            query,
            {"payment_id": payment_id}
        )

    return result.rowcount == 1


def is_unknown_query_due(payment_id):
    """Check whether a payment is currently eligible for a status query."""

    query = text("""
        SELECT id
        FROM dbo.payments
        WHERE id = :payment_id
          AND state = 'UNKNOWN'
          AND query_attempts < 3
          AND next_query_at IS NOT NULL
          AND next_query_at <= SYSUTCDATETIME()
    """)

    with engine.connect() as connection:
        result = connection.execute(
            query,
            {"payment_id": payment_id}
        ).first()

    return result is not None


def get_due_unknown_payments(limit=50):
    """Return UNKNOWN payments whose next query time has arrived."""

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or not 1 <= limit <= 200
    ):
        raise ValueError(
            "Limit must be an integer between 1 and 200."
        )

    query = text("""
        SELECT TOP (:limit) *
        FROM dbo.payments
        WHERE state = 'UNKNOWN'
          AND next_query_at IS NOT NULL
          AND next_query_at <= SYSUTCDATETIME()
          AND query_attempts < 3
        ORDER BY next_query_at ASC
    """)

    with engine.connect() as connection:
        rows = connection.execute(
            query,
            {"limit": limit}
        ).mappings().all()

    return [dict(row) for row in rows]


def callback_exists(biller_id, external_reference):
    query = text("""
        SELECT TOP 1 id
        FROM dbo.biller_callbacks
        WHERE biller_id = :biller_id
          AND external_ref = :external_ref
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {
                "biller_id": biller_id,
                "external_ref": external_reference
            }
        ).first()

    return row is not None


def record_callback(
    payment_id,
    biller_id,
    external_reference,
    result,
    payload
):
    """Store callbacks and detect conflicting duplicate results."""

    result = str(result).strip().upper()

    if result not in {"SUCCESS", "FAILED"}:
        raise ValueError(
            "Callback result must be SUCCESS or FAILED."
        )

    payload_json = json.dumps(
        payload or {},
        default=str
    )

    with engine.begin() as connection:
        existing = connection.execute(
            text("""
                SELECT id, payment_id, result
                FROM dbo.biller_callbacks
                    WITH (UPDLOCK, HOLDLOCK)
                WHERE biller_id = :biller_id
                  AND external_ref = :external_ref
            """),
            {
                "biller_id": biller_id,
                "external_ref": external_reference
            }
        ).mappings().first()

        if existing is not None:
            connection.execute(
                text("""
                    UPDATE dbo.biller_callbacks
                    SET is_duplicate = 1
                    WHERE id = :callback_id
                """),
                {"callback_id": existing["id"]}
            )

            conflict = (
                existing["payment_id"] != payment_id
                or existing["result"] != result
            )

            return {
                "success": not conflict,
                "duplicate": True,
                "conflict": conflict,
                "callback_id": existing["id"],
                "result": existing["result"]
            }

        callback_id = connection.execute(
            text("""
                INSERT INTO dbo.biller_callbacks (
                    payment_id,
                    biller_id,
                    external_ref,
                    result,
                    payload,
                    is_duplicate,
                    received_at
                )
                OUTPUT INSERTED.id
                VALUES (
                    :payment_id,
                    :biller_id,
                    :external_ref,
                    :result,
                    :payload,
                    0,
                    SYSUTCDATETIME()
                )
            """),
            {
                "payment_id": payment_id,
                "biller_id": biller_id,
                "external_ref": external_reference,
                "result": result,
                "payload": payload_json
            }
        ).scalar_one()

    return {
        "success": True,
        "duplicate": False,
        "conflict": False,
        "callback_id": callback_id,
        "result": result
    }


@contextmanager
def payment_processing_lock(payment_id):
    """Serialize payment resolution across database clients."""

    resource = f"PayLink:PaymentResolution:{payment_id}"

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                SET NOCOUNT ON;

                DECLARE @result INT;

                EXEC @result = sys.sp_getapplock
                    @Resource = :resource,
                    @LockMode = 'Exclusive',
                    @LockOwner = 'Transaction',
                    @LockTimeout = 15000,
                    @DbPrincipal = 'public';

                SELECT @result;
            """),
            {"resource": resource}
        ).scalar_one()

        if result < 0:
            raise RuntimeError(
                "Could not acquire payment processing lock."
            )

        yield
