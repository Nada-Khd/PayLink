import os
import runpy
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text

from app.database import engine


def create_fixtures(connection, token):
    user_id = connection.execute(
        text("""
            INSERT INTO dbo.users (
                phone, email, password_hash,
                full_name, role, language
            )
            OUTPUT INSERTED.id
            VALUES (
                :phone, :email, 'TEST_ONLY',
                'Notification Repository Test',
                'CUSTOMER', 'EN'
            )
        """),
        {
            "phone": f"TEST-{token[:12]}",
            "email": f"{token}@example.test",
        },
    ).scalar_one()

    wallet_id = connection.execute(
        text("""
            INSERT INTO dbo.wallets (
                owner_user_id, wallet_type, account_code
            )
            OUTPUT INSERTED.id
            VALUES (:user_id, 'CUSTOMER', :code)
        """),
        {
            "user_id": user_id,
            "code": f"TEST-{token}",
        },
    ).scalar_one()

    biller_id = connection.execute(
        text("""
            INSERT INTO dbo.billers (
                code, name, protocol, base_url
            )
            OUTPUT INSERTED.id
            VALUES (
                :code, 'Notification Test Biller',
                'REST_JSON', 'http://example.invalid'
            )
        """),
        {"code": f"TEST-{token}"},
    ).scalar_one()

    service_id = connection.execute(
        text("""
            INSERT INTO dbo.biller_services (
                biller_id, code, name,
                min_amount, max_amount
            )
            OUTPUT INSERTED.id
            VALUES (
                :biller_id, 'TEST-SERVICE',
                'Notification Test Service', 1, 10000
            )
        """),
        {"biller_id": biller_id},
    ).scalar_one()

    states = [
        "COMPLETED",
        "COMPLETED",
        "FAILED",
        "UNKNOWN",
        "REJECTED",
        "REFUNDED",
        "COMPLETED",
        "FAILED",
        "COMPLETED",
        "UNKNOWN",
    ]

    for index, state in enumerate(states):
        reference = f"TEST-{token}-{index}"

        payment_id = connection.execute(
            text("""
                INSERT INTO dbo.payments (
                    reference,
                    idempotency_key,
                    idempotency_expires_at,
                    payer_user_id,
                    wallet_id,
                    service_id,
                    amount,
                    fee,
                    total,
                    state
                )
                OUTPUT INSERTED.id
                VALUES (
                    :reference,
                    :reference,
                    DATEADD(DAY, 1, SYSUTCDATETIME()),
                    :user_id,
                    :wallet_id,
                    :service_id,
                    100.00,
                    2.50,
                    102.50,
                    :state
                )
            """),
            {
                "reference": reference,
                "user_id": user_id,
                "wallet_id": wallet_id,
                "service_id": service_id,
                "state": state,
            },
        ).scalar_one()

        connection.execute(
            text("""
                INSERT INTO dbo.payment_events (
                    payment_id, from_state,
                    to_state, reason
                )
                VALUES (
                    :payment_id, NULL,
                    :state, :reason
                )
            """),
            {
                "payment_id": payment_id,
                "state": state,
                "reason": f"Test event {index}",
            },
        )

    return {
        "user_id": user_id,
        "wallet_id": wallet_id,
        "biller_id": biller_id,
        "service_id": service_id,
    }


def cleanup_fixtures(fixtures):
    statements = [
        """
        DELETE FROM dbo.notifications
        WHERE user_id = :user_id
        """,
        """
        DELETE FROM dbo.payment_events
        WHERE payment_id IN (
            SELECT id FROM dbo.payments
            WHERE payer_user_id = :user_id
        )
        """,
        """
        DELETE FROM dbo.payments
        WHERE payer_user_id = :user_id
        """,
        """
        DELETE FROM dbo.wallets
        WHERE id = :wallet_id
        """,
        """
        DELETE FROM dbo.biller_services
        WHERE id = :service_id
        """,
        """
        DELETE FROM dbo.billers
        WHERE id = :biller_id
        """,
        """
        DELETE FROM dbo.users
        WHERE id = :user_id
        """,
    ]

    with engine.begin() as connection:
        for statement in statements:
            connection.execute(
                text(statement),
                fixtures,
            )

        remaining = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM dbo.users
                WHERE id = :user_id
            """),
            fixtures,
        ).scalar_one()

        assert remaining == 0

    print("Fixture cleanup completed.")


def main():
    if os.getenv("DB_SERVER") != "db":
        raise RuntimeError(
            "Run inside the isolated Docker API container."
        )

    if os.getenv("PAYLINK_REPOSITORY_TEST") != "1":
        raise RuntimeError(
            "Explicit test execution permission is required."
        )

    with engine.begin() as connection:
        for table in (
            "users",
            "payments",
            "payment_events",
            "notifications",
        ):
            count = connection.execute(
                text(f"SELECT COUNT(*) FROM dbo.{table}")
            ).scalar_one()

            if count != 0:
                raise RuntimeError(
                    f"Expected an empty {table} table."
                )

        fixtures = create_fixtures(
            connection,
            uuid4().hex,
        )

    print("Created 10 artificial payment events.")

    try:
        test_file = Path(__file__).with_name(
            "smoke_notification_repository.py"
        )

        runpy.run_path(
            str(test_file),
            run_name="__main__",
        )

    finally:
        cleanup_fixtures(fixtures)


if __name__ == "__main__":
    main()