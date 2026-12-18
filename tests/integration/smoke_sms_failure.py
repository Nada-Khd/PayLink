import time

from smoke_durable_notifications import (
    create_sent_payment,
    get_notifications,
    get_tasks,
)

from app.payments import payment_repository as repo


def wait_for_failed_delivery(payment_id):

    deadline = time.monotonic() + 60

    while time.monotonic() < deadline:

        tasks = get_tasks(payment_id)
        notifications = get_notifications(payment_id)

        if any(
            task["status"] == "DEAD_LETTER"
            for task in tasks
        ):
            raise AssertionError(
                f"Unexpected DEAD_LETTER: {tasks}"
            )

        if (
            len(tasks) == 1
            and len(notifications) == 2
            and tasks[0]["status"] == "PROCESSED"
        ):
            channels = {
                row["channel"]: row
                for row in notifications
            }

            assert set(channels) == {"SMS", "PUSH"}
            assert channels["PUSH"]["status"] == "SENT"
            assert channels["PUSH"]["retry_count"] == 0

            return tasks[0], channels["SMS"]

        time.sleep(0.5)

    raise AssertionError(
        f"Delivery timed out. "
        f"Tasks: {get_tasks(payment_id)}; "
        f"Notifications: {get_notifications(payment_id)}"
    )


def main():

    payment_id = create_sent_payment()

    repo.transition_payment(
        payment_id,
        "COMPLETED",
        "SMS failure integration test.",
    )

    payment = repo.get_payment_by_id(payment_id)

    assert payment["state"] == "COMPLETED"

    print("PASS 1: Payment completed.")

    task, notification = wait_for_failed_delivery(
        payment_id
    )

    assert notification["status"] == "UNDELIVERED"

    print("PASS 2: Failed SMS marked UNDELIVERED.")

    assert notification["retry_count"] == 3

    print("PASS 3: Three retries recorded.")

    assert task["status"] == "PROCESSED"

    print("PASS 4: Outbox task marked PROCESSED.")

    assert task["attempt_count"] == 1

    print("PASS 5: No unnecessary outbox retries.")

    assert task["processed_at"] is not None
    assert task["lock_token"] is None
    assert task["locked_until"] is None

    print("PASS 6: Task ownership released.")

    payment = repo.get_payment_by_id(payment_id)

    assert payment["state"] == "COMPLETED"

    print("PASS 7: SMS failure did not change payment state.")

    time.sleep(5)

    assert len(get_tasks(payment_id)) == 1
    assert len(get_notifications(payment_id)) == 2

    print("PASS 8: No duplicate records.")

    channels = {
        row["channel"]: row
        for row in get_notifications(payment_id)
    }

    assert set(channels) == {"SMS", "PUSH"}
    assert channels["PUSH"]["status"] == "SENT"
    assert channels["PUSH"]["retry_count"] == 0

    notification = channels["SMS"]

    assert notification["status"] == "UNDELIVERED"
    assert notification["retry_count"] == 3

    print("PASS 9: Terminal delivery result preserved.")

    print("\n===== FINAL RESULTS =====")
    print("Passed: 9")
    print("Failed: 0")
    print(f"PAYMENT_ID={payment_id}")


if __name__ == "__main__":
    main()