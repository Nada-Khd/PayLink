from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from sqlalchemy import text

from app.database import engine
from app.notifications import notification_repository as repo
from app.notifications.retry import DeliveryResult
from app.notifications.service import CustomerContact

passed = 0
failed = 0

test_message = f"REPOSITORY-TEST-{uuid4().hex}"


def run_test(name, test):
    global passed, failed

    try:
        test()
        passed += 1
        print(f"[PASS] {name}")

    except Exception as error:  # noqa: BLE001
        failed += 1
        print(f"[FAIL] {name}")
        print(f"       {type(error).__name__}: {error}")


def expect_value_error(action):
    try:
        action()
    except ValueError:
        return

    raise AssertionError("Expected ValueError.")


# ==========================================
# Load existing artificial test data
# ==========================================

with engine.connect() as connection:

    original_count = connection.execute(
        text("SELECT COUNT(*) FROM dbo.notifications")
    ).scalar_one()

    if original_count != 0:
        raise RuntimeError(
            "Expected an empty notifications table. "
            "Inspect existing records before running this test."
        )

    rows = connection.execute(text("""
        SELECT TOP 10
            e.id AS event_id,
            e.payment_id,
            e.to_state AS status,
            e.reason,
            p.payer_user_id AS user_id,
            p.reference,
            p.amount,
            p.total,
            u.phone,
            u.email,
            u.language
        FROM dbo.payment_events AS e
        JOIN dbo.payments AS p
            ON p.id = e.payment_id
        JOIN dbo.users AS u
            ON u.id = p.payer_user_id
        WHERE u.phone LIKE 'TEST-%'
        ORDER BY e.id
    """)).mappings().all()

    if len(rows) < 10:
        raise RuntimeError(
            "Not enough artificial payment events."
        )

    events = [dict(row) for row in rows]

    missing_user_id = connection.execute(
        text("SELECT MAX(id) + 1 FROM dbo.users")
    ).scalar_one()

    missing_event_id = connection.execute(
        text("SELECT MAX(id) + 1 FROM dbo.payment_events")
    ).scalar_one()


def create(index, channel="SMS", message=None):
    event = events[index]

    return repo.create_notification(
        user_id=event["user_id"],
        payment_id=event["payment_id"],
        event_id=event["event_id"],
        channel=channel,
        message=message or test_message,
    )


# ==========================================
# Customer lookup tests
# ==========================================

def test_customer_lookup():
    event = events[0]

    contact = repo.get_customer_contact(
        event["user_id"]
    )

    assert isinstance(contact, CustomerContact)
    assert contact.phone == event["phone"]
    assert contact.email == event["email"]
    assert contact.language == event["language"]
    assert contact.push_token is None


def test_missing_customer():
    expect_value_error(
        lambda: repo.get_customer_contact(
            missing_user_id
        )
    )


# ==========================================
# Payment event retrieval tests
# ==========================================

def test_payment_event():
    expected = events[0]

    event = repo.get_payment_event(
        expected["event_id"]
    )

    assert event is not None
    assert event["payment_event_id"] == expected["event_id"]
    assert event["payment_id"] == expected["payment_id"]
    assert event["user_id"] == expected["user_id"]
    assert event["payment_reference"] == expected["reference"]
    assert event["amount"] == expected["amount"]
    assert event["total"] == expected["total"]
    assert event["biller_name"]


def test_event_status_and_reason():
    for expected in events:
        event = repo.get_payment_event(
            expected["event_id"]
        )

        assert event["status"] == expected["status"]
        assert event["reason"] == expected["reason"]


def test_missing_event():
    assert repo.get_payment_event(
        missing_event_id
    ) is None


# ==========================================
# Notification creation tests
# ==========================================

def test_create_notification():
    result = create(0)

    assert result["created"] is True
    assert result["duplicate"] is False

    notification = result["notification"]

    assert notification["status"] == "PENDING"
    assert notification["retry_count"] == 0
    assert notification["channel"] == "SMS"
    assert notification["message"] == test_message

    assert (
        notification["payment_event_id"]
        == events[0]["event_id"]
    )


def test_get_notification_by_id():
    result = create(0)

    notification_id = result["notification"]["id"]

    stored = repo.get_notification_by_id(
        notification_id
    )

    assert stored is not None
    assert stored["id"] == notification_id
    assert stored["message"] == test_message


def test_get_existing_notification():
    event = events[0]

    existing = repo.get_existing_notification(
        event["event_id"],
        event["user_id"],
        "SMS",
    )

    assert existing is not None
    assert existing["message"] == test_message


# ==========================================
# Duplicate notification tests
# ==========================================

def test_duplicate_notification():
    first = create(0)
    second = create(0)

    assert second["created"] is False
    assert second["duplicate"] is True

    assert (
        first["notification"]["id"]
        == second["notification"]["id"]
    )


def test_conflicting_notification():
    expect_value_error(
        lambda: create(
            0,
            message=test_message + "-CONFLICT",
        )
    )


def test_different_channel():
    sms = create(0, channel="SMS")
    email = create(0, channel="EMAIL")

    assert email["created"] is True

    assert (
        sms["notification"]["id"]
        != email["notification"]["id"]
    )


# ==========================================
# Delivery result tests
# ==========================================

def test_successful_delivery():
    notification = create(1)["notification"]

    updated = repo.update_delivery_result(
        notification["id"],
        DeliveryResult("SENT", 0),
    )

    assert updated["status"] == "SENT"
    assert updated["retry_count"] == 0


def test_success_after_retries():
    notification = create(2)["notification"]

    updated = repo.update_delivery_result(
        notification["id"],
        DeliveryResult("SENT", 2),
    )

    assert updated["status"] == "SENT"
    assert updated["retry_count"] == 2


def test_undelivered():
    notification = create(3)["notification"]

    updated = repo.update_delivery_result(
        notification["id"],
        DeliveryResult("UNDELIVERED", 3),
    )

    assert updated["status"] == "UNDELIVERED"
    assert updated["retry_count"] == 3


def test_unexpected_delivery_error():
    notification = create(4)["notification"]

    updated = repo.update_delivery_result(
        notification["id"],
        DeliveryResult("ERROR", None),
    )

    assert updated["status"] == "UNDELIVERED"
    assert updated["retry_count"] is None


def test_invalid_delivery_result():
    notification = create(5)["notification"]

    expect_value_error(
        lambda: repo.update_delivery_result(
            notification["id"],
            DeliveryResult("INVALID", 0),
        )
    )

    expect_value_error(
        lambda: repo.update_delivery_result(
            notification["id"],
            DeliveryResult("SENT", -1),
        )
    )

    expect_value_error(
        lambda: repo.update_delivery_result(
            notification["id"],
            DeliveryResult("SENT", 4),
        )
    )

    expect_value_error(
        lambda: repo.update_delivery_result(
            notification["id"],
            DeliveryResult("SENT", None),
        )
    )

    stored = repo.get_notification_by_id(
        notification["id"]
    )

    assert stored["status"] == "PENDING"


def test_repeated_delivery_result():
    notification = create(6)["notification"]

    first = repo.update_delivery_result(
        notification["id"],
        DeliveryResult("SENT", 1),
    )

    second = repo.update_delivery_result(
        notification["id"],
        DeliveryResult("SENT", 1),
    )

    assert first == second


def test_conflicting_delivery_result():
    notification = create(7)["notification"]

    repo.update_delivery_result(
        notification["id"],
        DeliveryResult("SENT", 0),
    )

    expect_value_error(
        lambda: repo.update_delivery_result(
            notification["id"],
            DeliveryResult("UNDELIVERED", 3),
        )
    )

    stored = repo.get_notification_by_id(
        notification["id"]
    )

    assert stored["status"] == "SENT"
    assert stored["retry_count"] == 0


# ==========================================
# Concurrent notification creation
# ==========================================

def test_concurrent_creation():
    barrier = Barrier(5)

    def worker():
        barrier.wait(timeout=15)
        return create(8)

    with ThreadPoolExecutor(max_workers=5) as executor:

        futures = [
            executor.submit(worker)
            for _ in range(5)
        ]

        results = [
            future.result(timeout=30)
            for future in futures
        ]

    created_count = sum(
        result["created"]
        for result in results
    )

    duplicate_count = sum(
        result["duplicate"]
        for result in results
    )

    notification_ids = {
        result["notification"]["id"]
        for result in results
    }

    assert created_count == 1
    assert duplicate_count == 4
    assert len(notification_ids) == 1

    print("       Created:", created_count)
    print("       Duplicates:", duplicate_count)
    print("       Unique IDs:", len(notification_ids))


# ==========================================
# Execute tests
# ==========================================

tests = [
    ("Customer lookup", test_customer_lookup),
    ("Missing customer", test_missing_customer),
    ("Payment event retrieval", test_payment_event),
    ("Event status and reason", test_event_status_and_reason),
    ("Missing payment event", test_missing_event),
    ("Create notification", test_create_notification),
    ("Retrieve notification by ID", test_get_notification_by_id),
    ("Retrieve existing notification", test_get_existing_notification),
    ("Duplicate notification", test_duplicate_notification),
    ("Conflicting notification", test_conflicting_notification),
    ("Different notification channel", test_different_channel),
    ("Successful delivery", test_successful_delivery),
    ("Success after retries", test_success_after_retries),
    ("Undelivered notification", test_undelivered),
    ("Unexpected delivery error", test_unexpected_delivery_error),
    ("Invalid delivery result", test_invalid_delivery_result),
    ("Repeated delivery result", test_repeated_delivery_result),
    ("Conflicting delivery result", test_conflicting_delivery_result),
    ("Concurrent notification creation", test_concurrent_creation),
]


try:
    print("\n===== NOTIFICATION REPOSITORY TESTS =====")

    for name, test in tests:
        run_test(name, test)

finally:

    print("\n===== TEST DATA CLEANUP =====")

    with engine.begin() as connection:
        deleted = connection.execute(
            text("""
                DELETE FROM dbo.notifications
                WHERE message IN (:message, :conflict)
            """),
            {
                "message": test_message,
                "conflict": test_message + "-CONFLICT",
            },
        ).rowcount

        final_count = connection.execute(
            text("SELECT COUNT(*) FROM dbo.notifications")
        ).scalar_one()

    print("Deleted test notifications:", deleted)
    print("Original notification count:", original_count)
    print("Final notification count:", final_count)


print("\n===== FINAL RESULTS =====")
print("Passed:", passed)
print("Failed:", failed)
print("Total:", len(tests))

if failed or final_count != original_count:
    raise SystemExit(1)