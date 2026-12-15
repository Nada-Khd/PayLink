from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.database import engine


def enqueue_event(
    connection: Connection,
    payment_event_id: int,
    consumer: str,
) -> int:
    """Register an event using the caller's transaction."""

    consumer = consumer.strip().upper()

    if not consumer or len(consumer) > 50:
        raise ValueError("Invalid outbox consumer.")

    existing_id = connection.execute(
        text("""
            SELECT id
            FROM dbo.event_outbox WITH (UPDLOCK, HOLDLOCK)
            WHERE payment_event_id = :payment_event_id
              AND consumer = :consumer
        """),
        {
            "payment_event_id": payment_event_id,
            "consumer": consumer,
        },
    ).scalar_one_or_none()

    if existing_id is not None:
        return existing_id

    return connection.execute(
        text("""
            INSERT INTO dbo.event_outbox (
                payment_event_id,
                consumer
            )
            OUTPUT INSERTED.id
            VALUES (
                :payment_event_id,
                :consumer
            )
        """),
        {
            "payment_event_id": payment_event_id,
            "consumer": consumer,
        },
    ).scalar_one()


def get_task_by_id(task_id: int) -> dict | None:
    """Retrieve an outbox task by its primary key."""

    with engine.connect() as connection:
        row = connection.execute(
            text("""
                SELECT *
                FROM dbo.event_outbox
                WHERE id = :task_id
            """),
            {"task_id": task_id},
        ).mappings().one_or_none()

        return dict(row) if row is not None else None


def claim_next_task(
    consumer: str,
    lease_seconds: int = 60,
    max_attempts: int = 5,
) -> dict | None:
    """Atomically claim an available outbox task."""

    consumer = consumer.strip().upper()

    if not consumer or len(consumer) > 50:
        raise ValueError("Invalid outbox consumer.")

    if not 1 <= lease_seconds <= 3600:
        raise ValueError("Invalid lease duration.")

    if max_attempts < 1:
        raise ValueError("Invalid maximum attempts.")

    lock_token = str(uuid4())

    with engine.begin() as connection:
        row = connection.execute(
            text("""
                ;WITH next_task AS (
                    SELECT TOP (1) *
                    FROM dbo.event_outbox WITH (
                        UPDLOCK,
                        READPAST,
                        READCOMMITTEDLOCK
                    )
                    WHERE consumer = :consumer
                      AND attempt_count < :max_attempts
                      AND (
                          (
                              status = 'PENDING'
                              AND next_attempt_at
                                  <= SYSUTCDATETIME()
                          )
                          OR
                          (
                              status = 'PROCESSING'
                              AND locked_until
                                  <= SYSUTCDATETIME()
                          )
                      )
                    ORDER BY next_attempt_at, id
                )
                UPDATE next_task
                SET
                    status = 'PROCESSING',
                    attempt_count = attempt_count + 1,
                    lock_token = :lock_token,
                    locked_until = DATEADD(
                        SECOND,
                        :lease_seconds,
                        SYSUTCDATETIME()
                    )
                OUTPUT INSERTED.*;
            """),
            {
                "consumer": consumer,
                "max_attempts": max_attempts,
                "lock_token": lock_token,
                "lease_seconds": lease_seconds,
            },
        ).mappings().one_or_none()

        return dict(row) if row is not None else None


def renew_lease(
    task_id: int,
    lock_token: str,
    lease_seconds: int = 60,
) -> bool:
    """Extend an active processing lease."""

    if not 1 <= lease_seconds <= 3600:
        raise ValueError("Invalid lease duration.")

    with engine.begin() as connection:
        updated_id = connection.execute(
            text("""
                UPDATE dbo.event_outbox
                SET locked_until = DATEADD(
                    SECOND,
                    :lease_seconds,
                    SYSUTCDATETIME()
                )
                OUTPUT INSERTED.id
                WHERE id = :task_id
                  AND status = 'PROCESSING'
                  AND lock_token = :lock_token
                  AND locked_until > SYSUTCDATETIME()
            """),
            {
                "task_id": task_id,
                "lock_token": str(lock_token),
                "lease_seconds": lease_seconds,
            },
        ).scalar_one_or_none()

        return updated_id is not None

def mark_processed(
    task_id: int,
    lock_token: str,
) -> bool:
    """Complete a task owned by the current worker."""

    with engine.begin() as connection:
        updated_id = connection.execute(
            text("""
                UPDATE dbo.event_outbox
                SET
                    status = 'PROCESSED',
                    processed_at = SYSUTCDATETIME(),
                    locked_until = NULL,
                    lock_token = NULL,
                    last_error = NULL
                OUTPUT INSERTED.id
                WHERE id = :task_id
                  AND status = 'PROCESSING'
                  AND lock_token = :lock_token
                  AND locked_until > SYSUTCDATETIME()
            """),
            {
                "task_id": task_id,
                "lock_token": str(lock_token),
            },
        ).scalar_one_or_none()

        return updated_id is not None

def mark_failed(
    task_id: int,
    lock_token: str,
    error_message: str,
    max_attempts: int = 5,
) -> bool:
    """Schedule another attempt or dead-letter a task."""

    if max_attempts < 1:
        raise ValueError("Invalid maximum attempts.")

    error_message = (
        error_message.strip() or "Unknown processing error."
    )[:1000]

    with engine.begin() as connection:
        updated_id = connection.execute(
            text("""
                UPDATE dbo.event_outbox
                SET
                    status = CASE
                        WHEN attempt_count >= :max_attempts
                            THEN 'DEAD_LETTER'
                        ELSE 'PENDING'
                    END,
                    next_attempt_at = CASE
                        WHEN attempt_count >= :max_attempts
                            THEN next_attempt_at
                        ELSE DATEADD(
                            SECOND,
                            CASE
                                WHEN attempt_count = 1 THEN 30
                                WHEN attempt_count = 2 THEN 60
                                WHEN attempt_count = 3 THEN 120
                                ELSE 240
                            END,
                            SYSUTCDATETIME()
                        )
                    END,
                    locked_until = NULL,
                    lock_token = NULL,
                    last_error = :error_message
                OUTPUT INSERTED.id
                WHERE id = :task_id
                  AND status = 'PROCESSING'
                  AND lock_token = :lock_token
                  AND locked_until > SYSUTCDATETIME()
            """),
            {
                "task_id": task_id,
                "lock_token": str(lock_token),
                "error_message": error_message,
                "max_attempts": max_attempts,
            },
        ).scalar_one_or_none()

        return updated_id is not None

def expire_exhausted_tasks(
    consumer: str,
    max_attempts: int = 5,
) -> int:
    """Dead-letter exhausted tasks without active owners."""

    consumer = consumer.strip().upper()

    if not consumer or len(consumer) > 50:
        raise ValueError("Invalid outbox consumer.")

    if max_attempts < 1:
        raise ValueError("Invalid maximum attempts.")

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE dbo.event_outbox
                SET
                    status = 'DEAD_LETTER',
                    locked_until = NULL,
                    lock_token = NULL,
                    last_error = COALESCE(
                        last_error,
                        'Maximum processing attempts exhausted.'
                    )
                OUTPUT INSERTED.id
                WHERE consumer = :consumer
                  AND attempt_count >= :max_attempts
                  AND (
                      status = 'PENDING'
                      OR (
                          status = 'PROCESSING'
                          AND locked_until
                              <= SYSUTCDATETIME()
                      )
                  )
            """),
            {
                "consumer": consumer,
                "max_attempts": max_attempts,
            },
        ).scalars().all()

        return len(result)