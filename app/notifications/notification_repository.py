from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import engine
from app.notifications.retry import DeliveryResult
from app.notifications.service import CustomerContact


def get_customer_contact(user_id: int) -> CustomerContact:
    """Retrieve the customer's contact information."""

    query = text("""
        SELECT phone, email, language
        FROM dbo.users
        WHERE id = :user_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {"user_id": user_id},
        ).mappings().first()

    if row is None:
        raise ValueError("Customer not found.")

    return CustomerContact(
        phone=row["phone"],
        email=row["email"],
        language=row["language"],
    )


def get_payment_event(event_id: int) -> dict | None:
    """Retrieve payment information for a specific event."""

    query = text("""
        SELECT
            e.id AS payment_event_id,
            e.payment_id,
            e.from_state,
            e.to_state AS status,
            e.reason,
            e.created_at,
            p.reference AS payment_reference,
            p.payer_user_id AS user_id,
            p.amount,
            p.fee,
            p.total,
            b.name AS biller_name
        FROM dbo.payment_events AS e
        INNER JOIN dbo.payments AS p
            ON p.id = e.payment_id
        INNER JOIN dbo.biller_services AS s
            ON s.id = p.service_id
        INNER JOIN dbo.billers AS b
            ON b.id = s.biller_id
        WHERE e.id = :event_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {"event_id": event_id},
        ).mappings().first()

    return dict(row) if row is not None else None


def get_notification_by_id(
    notification_id: int,
) -> dict | None:
    """Retrieve a notification using its database ID."""

    query = text("""
        SELECT *
        FROM dbo.notifications
        WHERE id = :notification_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {"notification_id": notification_id},
        ).mappings().first()

    return dict(row) if row is not None else None


def get_existing_notification(
    event_id: int,
    user_id: int,
    channel: str,
) -> dict | None:
    """Find a notification registered for an event."""

    query = text("""
        SELECT *
        FROM dbo.notifications
        WHERE payment_event_id = :event_id
          AND user_id = :user_id
          AND channel = :channel
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {
                "event_id": event_id,
                "user_id": user_id,
                "channel": channel,
            },
        ).mappings().first()

    return dict(row) if row is not None else None


def create_notification(
    user_id: int,
    payment_id: int,
    event_id: int,
    channel: str,
    message: str,
) -> dict:
    """Register a pending notification once per event."""

    if channel not in {"SMS", "EMAIL", "PUSH"}:
        raise ValueError("Invalid notification channel.")

    if not message.strip():
        raise ValueError("Notification message is required.")

    query = text("""
        INSERT INTO dbo.notifications (
            user_id,
            payment_id,
            payment_event_id,
            channel,
            message,
            status,
            retry_count,
            created_at
        )
        OUTPUT INSERTED.id
        VALUES (
            :user_id,
            :payment_id,
            :event_id,
            :channel,
            :message,
            'PENDING',
            0,
            SYSUTCDATETIME()
        )
    """)

    try:
        with engine.begin() as connection:
            notification_id = connection.execute(
                query,
                {
                    "user_id": user_id,
                    "payment_id": payment_id,
                    "event_id": event_id,
                    "channel": channel,
                    "message": message,
                },
            ).scalar_one()

    except IntegrityError as error:
        if (
            "UX_notifications_event_user_channel"
            not in str(error)
        ):
            raise

        existing = get_existing_notification(
            event_id,
            user_id,
            channel,
        )

        if existing is None:
            raise

        if (
            existing["payment_id"] != payment_id
            or existing["message"] != message
        ):
            raise ValueError(
                "Notification conflicts with an existing record."
            ) from error

        return {
            "created": False,
            "duplicate": True,
            "notification": existing,
        }

    return {
        "created": True,
        "duplicate": False,
        "notification": get_notification_by_id(
            notification_id
        ),
    }


def update_delivery_result(
    notification_id: int,
    result: DeliveryResult,
) -> dict:
    """Persist the outcome of a notification attempt."""

    status = result.status
    retry_count = result.retry_count

    if status == "ERROR":
        status = "UNDELIVERED"

    if status not in {"SENT", "UNDELIVERED"}:
        raise ValueError("Invalid delivery result.")

    if retry_count is not None and not (
        0 <= retry_count <= 3
    ):
        raise ValueError("Invalid retry count.")

    if status == "SENT" and retry_count is None:
        raise ValueError(
            "Successful delivery requires a retry count."
        )

    query = text("""
        UPDATE dbo.notifications
        SET status = :status,
            retry_count = :retry_count
        WHERE id = :notification_id
          AND status = 'PENDING'
    """)

    with engine.begin() as connection:
        updated = connection.execute(
            query,
            {
                "notification_id": notification_id,
                "status": status,
                "retry_count": retry_count,
            },
        ).rowcount

    notification = get_notification_by_id(
        notification_id
    )

    if notification is None:
        raise ValueError("Notification not found.")

    if updated != 1 and (
        notification["status"] != status
        or notification["retry_count"] != retry_count
    ):
        raise ValueError(
            "Notification already has a different delivery result."
        )

    return notification