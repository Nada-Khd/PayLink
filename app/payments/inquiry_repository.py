import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from app.database import engine

INQUIRY_VALIDITY_MINUTES = 15


def create_inquiry(
    customer_id,
    service_id,
    input_values,
    amount_due,
    fee,
    status="OK"
):
    """Save a bill inquiry and return its ID."""

    amount_due = Decimal(str(amount_due))
    fee = Decimal(str(fee))

    if not amount_due.is_finite() or amount_due < 0:
        raise ValueError("Invalid inquiry amount.")

    if not fee.is_finite() or fee < 0:
        raise ValueError("Invalid inquiry fee.")

    total = amount_due + fee
    created_at = datetime.now(UTC).replace(tzinfo=None)
    expires_at = created_at + timedelta(
        minutes=INQUIRY_VALIDITY_MINUTES
    )

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                INSERT INTO dbo.bill_inquiries (
                    customer_id,
                    service_id,
                    input_values,
                    amount_due,
                    fee,
                    total,
                    status,
                    created_at,
                    expires_at
                )
                OUTPUT INSERTED.id
                VALUES (
                    :customer_id,
                    :service_id,
                    :input_values,
                    :amount_due,
                    :fee,
                    :total,
                    :status,
                    :created_at,
                    :expires_at
                )
            """),
            {
                "status": status,
                "customer_id": customer_id,
                "service_id": service_id,
                "input_values": json.dumps(input_values),
                "amount_due": amount_due,
                "fee": fee,
                "total": total,
                "created_at": created_at,
                "expires_at": expires_at
            }
        )

        inquiry_id = result.scalar_one()

    return inquiry_id


def get_inquiry_by_id(inquiry_id):
    """Retrieve an inquiry by its ID."""

    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT *
                FROM dbo.bill_inquiries
                WHERE id = :inquiry_id
            """),
            {"inquiry_id": inquiry_id}
        ).mappings().first()

    return dict(result) if result else None
