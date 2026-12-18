import time
import traceback
from uuid import uuid4

from sqlalchemy import text

from app.database import engine
from app.payments import payment_repository as repo

CREATED_PAYMENTS = []


def create_test_payment():
    with engine.begin() as connection:

        source = connection.execute(
            text("""
                SELECT TOP 1
                    p.payer_user_id,
                    p.wallet_id,
                    p.service_id,
                    p.amount,
                    p.fee,
                    p.total
                FROM dbo.payments AS p
                INNER JOIN dbo.users AS u
                    ON u.id = p.payer_user_id
                WHERE u.phone LIKE 'TEST-%'
                ORDER BY p.id DESC
            """)
        ).mappings().first()

        assert source is not None, (
            "No synthetic test payment available."
        )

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
                    commission,
                    state
                )
                OUTPUT INSERTED.id
                VALUES (
                    :reference,
                    :idempotency_key,
                    DATEADD(
                        HOUR, 24, SYSUTCDATETIME()
                    ),
                    :payer_user_id,
                    :wallet_id,
                    :service_id,
                    :amount,
                    :fee,
                    :total,
                    0,
                    'INITIATED'
                )
            """),
            {
                **dict(source),
                "reference": f"DUR-{uuid4().hex}",
                "idempotency_key": uuid4().hex,
            },
        ).scalar_one()

        connection.execute(
            text("""
                INSERT INTO dbo.payment_events (
                    payment_id,
                    from_state,
                    to_state,
                    reason
                )
                VALUES (
                    :payment_id,
                    NULL,
                    'INITIATED',
                    'Durable notification test.'
                )
            """),
            {"payment_id": payment_id},
        )

    CREATED_PAYMENTS.append(payment_id)

    return payment_id


def create_sent_payment():
    payment_id = create_test_payment()

    repo.transition_payment(
        payment_id,
        "FUNDS_HELD",
        "Synthetic test hold.",
    )

    repo.transition_payment(
        payment_id,
        "SENT_TO_BILLER",
        "Synthetic test submission.",
    )

    return payment_id


def get_tasks(payment_id):
    with engine.connect() as connection:

        rows = connection.execute(
            text("""
                SELECT
                    o.*,
                    e.to_state AS event_state
                FROM dbo.event_outbox AS o
                INNER JOIN dbo.payment_events AS e
                    ON e.id = o.payment_event_id
                WHERE e.payment_id = :payment_id
                  AND o.consumer = 'NOTIFICATIONS'
                ORDER BY o.id
            """),
            {"payment_id": payment_id},
        ).mappings().all()

    return [dict(row) for row in rows]


def get_notifications(payment_id):
    with engine.connect() as connection:

        rows = connection.execute(
            text("""
                SELECT
                    n.*,
                    e.to_state AS event_state
                FROM dbo.notifications AS n
                INNER JOIN dbo.payment_events AS e
                    ON e.id = n.payment_event_id
                WHERE n.payment_id = :payment_id
                ORDER BY n.id
            """),
            {"payment_id": payment_id},
        ).mappings().all()

    return [dict(row) for row in rows]


def wait_for_delivery(
    payment_id,
    expected_count=1,
    timeout=30,
):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        tasks = get_tasks(payment_id)
        notifications = get_notifications(payment_id)

        if any(
            task["status"] == "DEAD_LETTER"
            for task in tasks
        ):
            raise AssertionError(
                f"Task moved to DEAD_LETTER: {tasks}"
            )

        if (
            len(tasks) == expected_count
            and len(notifications) == expected_count * 2
            and all(
                task["status"] == "PROCESSED"
                for task in tasks
            )
        ):
            for task in tasks:
                assert task["processed_at"] is not None
                assert task["lock_token"] is None
                assert task["locked_until"] is None
                assert task["attempt_count"] == 1

            for notification in notifications:
                assert notification["status"] == "SENT"
                assert notification["channel"] in {"SMS", "PUSH"}
                assert notification["retry_count"] == 0

            expected = {
                (task["payment_event_id"], channel)
                for task in tasks
                for channel in ("SMS", "PUSH")
            }

            actual = {
                (row["payment_event_id"], row["channel"])
                for row in notifications
            }

            assert actual == expected

            return tasks, notifications

        time.sleep(0.5)

    raise AssertionError(
        f"Delivery timed out. "
        f"Tasks: {get_tasks(payment_id)}; "
        f"Notifications: {get_notifications(payment_id)}"
    )


def test_completed_payment():
    payment_id = create_sent_payment()

    repo.transition_payment(
        payment_id,
        "COMPLETED",
        "Payment completed.",
    )

    tasks, notifications = wait_for_delivery(
        payment_id
    )

    assert tasks[0]["event_state"] == "COMPLETED"
    assert notifications[0]["event_state"] == "COMPLETED"

    assert (
        tasks[0]["payment_event_id"]
        == notifications[0]["payment_event_id"]
    )


def test_unknown_payment():
    payment_id = create_sent_payment()

    repo.transition_payment(
        payment_id,
        "UNKNOWN",
        "Biller response timed out.",
    )

    tasks, notifications = wait_for_delivery(
        payment_id
    )

    assert tasks[0]["event_state"] == "UNKNOWN"
    assert notifications[0]["event_state"] == "UNKNOWN"


def test_rejected_payment():
    payment_id = create_test_payment()

    repo.transition_payment(
        payment_id,
        "REJECTED",
        "Insufficient funds.",
    )

    tasks, notifications = wait_for_delivery(
        payment_id
    )

    assert tasks[0]["event_state"] == "REJECTED"
    assert notifications[0]["event_state"] == "REJECTED"


def test_failed_and_refunded_payment():
    payment_id = create_sent_payment()

    repo.transition_payment(
        payment_id,
        "FAILED",
        "Biller rejected payment.",
    )

    repo.transition_payment(
        payment_id,
        "REFUNDED",
        "Customer funds released.",
    )

    tasks, notifications = wait_for_delivery(
        payment_id,
        expected_count=2,
    )

    assert {
        task["event_state"]
        for task in tasks
    } == {"FAILED", "REFUNDED"}

    assert {
        notification["event_state"]
        for notification in notifications
    } == {"FAILED", "REFUNDED"}


def test_duplicate_completed_transition():
    payment_id = create_sent_payment()

    repo.transition_payment(
        payment_id,
        "COMPLETED",
        "Payment completed.",
    )

    wait_for_delivery(payment_id)

    repo.transition_payment(
        payment_id,
        "COMPLETED",
        "Repeated completion.",
    )

    time.sleep(3)

    assert len(get_tasks(payment_id)) == 1
    assert len(get_notifications(payment_id)) == 2


def test_non_notifiable_states():
    payment_id = create_sent_payment()

    time.sleep(3)

    assert get_tasks(payment_id) == []
    assert get_notifications(payment_id) == []


def test_unknown_then_completed():
    payment_id = create_sent_payment()

    repo.transition_payment(
        payment_id,
        "UNKNOWN",
        "Biller response timed out.",
    )

    wait_for_delivery(payment_id)

    repo.transition_payment(
        payment_id,
        "COMPLETED",
        "Biller confirmed payment.",
    )

    tasks, notifications = wait_for_delivery(
        payment_id,
        expected_count=2,
    )

    assert {
        task["event_state"]
        for task in tasks
    } == {"UNKNOWN", "COMPLETED"}

    assert {
        notification["event_state"]
        for notification in notifications
    } == {"UNKNOWN", "COMPLETED"}


def main():
    tests = [
        test_completed_payment,
        test_unknown_payment,
        test_rejected_payment,
        test_failed_and_refunded_payment,
        test_duplicate_completed_transition,
        test_non_notifiable_states,
        test_unknown_then_completed,
    ]

    passed = 0
    failed = 0

    for test in tests:

        print(f"\n===== {test.__name__} =====")

        try:
            test()
            print("PASS")
            passed += 1

        except Exception:  # noqa: BLE001
            print("FAIL")
            traceback.print_exc()
            failed += 1

    print("\n===== FINAL RESULTS =====")
    print("Passed:", passed)
    print("Failed:", failed)
    print("Total:", len(tests))

    print("\nSynthetic payment IDs:")
    print(CREATED_PAYMENTS)

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()