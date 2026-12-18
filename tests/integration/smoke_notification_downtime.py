import sys

from smoke_durable_notifications import (
    create_sent_payment,
    get_notifications,
    get_tasks,
    wait_for_delivery,
)
from sqlalchemy import text

from app.database import engine
from app.payments import payment_repository as repo


def prepare():

    payment_id = create_sent_payment()

    repo.transition_payment(
        payment_id,
        "COMPLETED",
        "Worker downtime test.",
    )

    payment = repo.get_payment_by_id(payment_id)

    assert payment["state"] == "COMPLETED"

    tasks = get_tasks(payment_id)

    assert len(tasks) == 1
    assert tasks[0]["status"] == "PENDING"
    assert tasks[0]["attempt_count"] == 0
    assert tasks[0]["lock_token"] is None
    assert tasks[0]["processed_at"] is None

    assert get_notifications(payment_id) == []

    print("PASS: Payment completed while worker was offline.")
    print("PASS: Notification task persisted.")
    print("PASS: Task remains PENDING.")
    print("PASS: No notification sent prematurely.")

    print(f"\nPAYMENT_ID={payment_id}")


def verify(payment_id):

    tasks, notifications = wait_for_delivery(
        payment_id,
        timeout=60,
    )

    assert len(tasks) == 1
    assert len(notifications) == 2

    assert tasks[0]["status"] == "PROCESSED"
    assert tasks[0]["attempt_count"] == 1

    assert {
        row["channel"] for row in notifications
    } == {"SMS", "PUSH"}

    for row in notifications:
        assert row["status"] == "SENT"
        assert row["retry_count"] == 0

    assert all(
        row["payment_event_id"] == tasks[0]["payment_event_id"]
        for row in notifications
    )

    print("PASS: Worker recovered the queued task.")
    print("PASS: Notification delivered.")
    print("PASS: Task marked PROCESSED.")
    print("PASS: Exactly two notification records exist.")


def verify_duplicate(payment_id):

    with engine.connect() as connection:

        count = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM dbo.notifications
                WHERE payment_id = :payment_id
            """),
            {"payment_id": payment_id},
        ).scalar_one()

    assert count == 2

    notifications = get_notifications(payment_id)

    assert {
        row["channel"] for row in notifications
    } == {"SMS", "PUSH"}

    tasks = get_tasks(payment_id)

    assert len(tasks) == 1
    assert tasks[0]["status"] == "PROCESSED"
    assert tasks[0]["attempt_count"] == 1

    print("PASS: Restart did not reprocess completed task.")
    print("PASS: No duplicate notification record.")


if __name__ == "__main__":

    mode = sys.argv[1]

    if mode == "prepare":
        prepare()

    elif mode == "verify":
        verify(int(sys.argv[2]))

    elif mode == "duplicate":
        verify_duplicate(int(sys.argv[2]))

    else:
        raise ValueError("Invalid test mode.")