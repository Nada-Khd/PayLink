import os
import sys
import time
from uuid import uuid4

from run_notification_repository_tests import (
    cleanup_fixtures,
    create_fixtures,
)
from sqlalchemy import text

from app.database import engine
from app.events.outbox_repository import (
    enqueue_event,
    get_task_by_id,
)

CONSUMER = "NOTIFICATIONS"
TEST_NAME = "Notification Repository Test"


def get_fixture_ids():
    with engine.connect() as connection:
        row = connection.execute(
            text("""
                SELECT
                    u.id AS user_id,
                    w.id AS wallet_id,
                    s.id AS service_id,
                    s.biller_id
                FROM dbo.users u
                JOIN dbo.wallets w
                    ON w.owner_user_id = u.id
                JOIN dbo.payments p
                    ON p.payer_user_id = u.id
                JOIN dbo.biller_services s
                    ON s.id = p.service_id
                WHERE u.full_name = :name
                GROUP BY u.id, w.id, s.id, s.biller_id
            """),
            {"name": TEST_NAME},
        ).mappings().one()

    return dict(row)


def get_event_ids(user_id):
    with engine.connect() as connection:
        return connection.execute(
            text("""
                SELECT e.id
                FROM dbo.payment_events e
                JOIN dbo.payments p
                    ON p.id = e.payment_id
                WHERE p.payer_user_id = :user_id
                ORDER BY e.id
            """),
            {"user_id": user_id},
        ).scalars().all()


def get_tasks(user_id):
    with engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT o.*
                FROM dbo.event_outbox o
                JOIN dbo.payment_events e
                    ON e.id = o.payment_event_id
                JOIN dbo.payments p
                    ON p.id = e.payment_id
                WHERE p.payer_user_id = :user_id
                  AND o.consumer = :consumer
                ORDER BY o.id
            """),
            {
                "user_id": user_id,
                "consumer": CONSUMER,
            },
        ).mappings().all()

    return [dict(row) for row in rows]


def get_notifications(user_id):
    with engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT *
                FROM dbo.notifications
                WHERE user_id = :user_id
                ORDER BY id
            """),
            {"user_id": user_id},
        ).mappings().all()

    return [dict(row) for row in rows]


def prepare():
    with engine.begin() as connection:
        for table in (
            "users",
            "payments",
            "payment_events",
            "notifications",
            "event_outbox",
        ):
            count = connection.execute(
                text(f"SELECT COUNT(*) FROM dbo.{table}")
            ).scalar_one()

            assert count == 0, f"Expected empty {table}."

        fixtures = create_fixtures(
            connection,
            uuid4().hex,
        )

        event_ids = connection.execute(
            text("""
                SELECT e.id
                FROM dbo.payment_events e
                JOIN dbo.payments p
                    ON p.id = e.payment_id
                WHERE p.payer_user_id = :user_id
                ORDER BY e.id
            """),
            fixtures,
        ).scalars().all()

        assert len(event_ids) == 10

        for event_id in event_ids:
            first = enqueue_event(
                connection,
                event_id,
                CONSUMER,
            )

            second = enqueue_event(
                connection,
                event_id,
                CONSUMER,
            )

            assert first == second

    print("PASS: Created 10 artificial payment events.")
    print("PASS: Duplicate enqueue requests prevented.")

    verify_pending()


def verify_pending():
    fixtures = get_fixture_ids()
    tasks = get_tasks(fixtures["user_id"])

    assert len(tasks) == 10

    for task in tasks:
        assert task["status"] == "PENDING"
        assert task["attempt_count"] == 0

        stored = get_task_by_id(task["id"])

        assert stored is not None
        assert stored["status"] == "PENDING"

    assert get_notifications(fixtures["user_id"]) == []

    print("PASS: All 10 tasks remain pending.")
    print("PASS: No notifications while worker is stopped.")


def verify_processed():
    fixtures = get_fixture_ids()
    user_id = fixtures["user_id"]

    deadline = time.monotonic() + 60

    while time.monotonic() < deadline:
        tasks = get_tasks(user_id)

        if len(tasks) == 10 and all(
            task["status"] == "PROCESSED"
            for task in tasks
        ):
            break

        time.sleep(1)

    else:
        raise AssertionError(
            f"Worker did not finish: {get_tasks(user_id)}"
        )

    for task in tasks:
        assert task["attempt_count"] == 1
        assert task["processed_at"] is not None
        assert task["locked_until"] is None
        assert task["lock_token"] is None
        assert task["last_error"] is None

    notifications = get_notifications(user_id)

    assert len(notifications) == 20, notifications

    for event_id in get_event_ids(user_id):
        entries = [
            row for row in notifications
            if row["payment_event_id"] == event_id
        ]

        assert len(entries) == 2

        assert {
            row["channel"] for row in entries
        } == {"SMS", "PUSH"}

        for row in entries:
            assert row["status"] == "SENT"
            assert row["retry_count"] == 0
            assert row["message"].strip()

    print("PASS: All 10 outbox tasks processed.")
    print("PASS: 10 SMS notifications sent.")
    print("PASS: 10 PUSH notifications sent.")
    print("PASS: No duplicate notifications.")
    print("PASS: All processing leases released.")


def cleanup():
    fixtures = get_fixture_ids()

    with engine.begin() as connection:
        connection.execute(
            text("""
                DELETE FROM dbo.event_outbox
                WHERE payment_event_id IN (
                    SELECT e.id
                    FROM dbo.payment_events e
                    JOIN dbo.payments p
                        ON p.id = e.payment_id
                    WHERE p.payer_user_id = :user_id
                )
            """),
            fixtures,
        )

    cleanup_fixtures(fixtures)

    with engine.connect() as connection:
        for table in (
            "users",
            "payments",
            "payment_events",
            "notifications",
            "event_outbox",
        ):
            count = connection.execute(
                text(f"SELECT COUNT(*) FROM dbo.{table}")
            ).scalar_one()

            assert count == 0, (table, count)

    print("PASS: All worker test fixtures removed.")


def main():
    if os.getenv("DB_SERVER") != "db":
        raise RuntimeError("Use the isolated Docker container.")

    if os.getenv("PAYLINK_WORKER_TEST") != "1":
        raise RuntimeError("Explicit test permission required.")

    actions = {
        "prepare": prepare,
        "pending": verify_pending,
        "verify": verify_processed,
        "cleanup": cleanup,
    }

    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        raise SystemExit(
            "Use prepare, pending, verify, or cleanup."
        )

    actions[sys.argv[1]]()


if __name__ == "__main__":
    main()