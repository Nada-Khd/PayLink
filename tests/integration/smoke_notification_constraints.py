from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import engine

passed = 0
failed = 0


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


def insert_notification(
    connection,
    user_id,
    payment_id,
    event_id,
    channel="SMS",
    status="PENDING",
    retry_count=0,
):
    return connection.execute(
        text("""
            INSERT INTO dbo.notifications (
                user_id,
                payment_id,
                payment_event_id,
                channel,
                message,
                status,
                retry_count
            )
            OUTPUT INSERTED.id
            VALUES (
                :user_id,
                :payment_id,
                :event_id,
                :channel,
                :message,
                :status,
                :retry_count
            )
        """),
        {
            "user_id": user_id,
            "payment_id": payment_id,
            "event_id": event_id,
            "channel": channel,
            "message": "Notification constraint test",
            "status": status,
            "retry_count": retry_count,
        },
    ).scalar_one()


def expect_success(action):
    with engine.connect() as connection:
        transaction = connection.begin()

        try:
            action(connection)
        finally:
            transaction.rollback()


def expect_rejection(action, expected_error):
    with engine.connect() as connection:
        transaction = connection.begin()

        try:
            action(connection)

        except IntegrityError as error:
            if expected_error.lower() not in str(error).lower():
                raise AssertionError(
                    f"Unexpected constraint error: {error}"
                ) from error

        else:
            raise AssertionError(
                "Database accepted an invalid notification."
            )

        finally:
            transaction.rollback()


# ==========================================
# Load existing test payment information
# ==========================================

with engine.connect() as connection:

    original_count = connection.execute(
        text("SELECT COUNT(*) FROM dbo.notifications")
    ).scalar_one()

    payment = connection.execute(text("""
        SELECT TOP 1
            p.id AS payment_id,
            p.payer_user_id AS user_id
        FROM dbo.payments p
        JOIN dbo.payment_events e
            ON e.payment_id = p.id
        GROUP BY p.id, p.payer_user_id
        HAVING COUNT(*) >= 2
        ORDER BY p.id
    """)).mappings().first()

    if payment is None:
        raise RuntimeError(
            "No payment with at least two events was found."
        )

    payment_id = payment["payment_id"]
    user_id = payment["user_id"]

    events = connection.execute(
        text("""
            SELECT TOP 2 id
            FROM dbo.payment_events
            WHERE payment_id = :payment_id
            ORDER BY id
        """),
        {"payment_id": payment_id},
    ).scalars().all()

    event_id = events[0]
    second_event_id = events[1]

    other_event_id = connection.execute(
        text("""
            SELECT TOP 1 id
            FROM dbo.payment_events
            WHERE payment_id <> :payment_id
            ORDER BY id
        """),
        {"payment_id": payment_id},
    ).scalar_one()

    missing_event_id = connection.execute(
        text("""
            SELECT COALESCE(MAX(id), 0) + 1
            FROM dbo.payment_events
        """)
    ).scalar_one()


print("\n===== TEST DATA =====")
print("User ID:", user_id)
print("Payment ID:", payment_id)
print("First event:", event_id)
print("Second event:", second_event_id)
print("Other payment event:", other_event_id)
print("Original notification count:", original_count)


# ==========================================
# Test 1: Valid notification
# ==========================================

def test_valid_notification():
    def action(connection):
        notification_id = insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
        )

        assert notification_id is not None

    expect_success(action)


# ==========================================
# Test 2: Duplicate notification
# ==========================================

def test_duplicate_notification():
    def action(connection):
        insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
        )

        insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
        )

    expect_rejection(
        action,
        "UX_notifications_event_user_channel",
    )


# ==========================================
# Test 3: Different channel
# ==========================================

def test_different_channel():
    def action(connection):
        first = insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
            channel="SMS",
        )

        second = insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
            channel="EMAIL",
        )

        assert first != second

    expect_success(action)


# ==========================================
# Test 4: Different event
# ==========================================

def test_different_event():
    def action(connection):
        first = insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
        )

        second = insert_notification(
            connection,
            user_id,
            payment_id,
            second_event_id,
        )

        assert first != second

    expect_success(action)


# ==========================================
# Test 5: Event belongs to another payment
# ==========================================

def test_wrong_payment_event():
    expect_rejection(
        lambda connection: insert_notification(
            connection,
            user_id,
            payment_id,
            other_event_id,
        ),
        "FK_notifications_payment_events",
    )


# ==========================================
# Test 6: Nonexistent event
# ==========================================

def test_missing_event():
    expect_rejection(
        lambda connection: insert_notification(
            connection,
            user_id,
            payment_id,
            missing_event_id,
        ),
        "FK_notifications_payment_events",
    )


# ==========================================
# Test 7: Event without payment ID
# ==========================================

def test_event_without_payment():
    expect_rejection(
        lambda connection: insert_notification(
            connection,
            user_id,
            None,
            event_id,
        ),
        "CK_notifications_event_payment",
    )


# ==========================================
# Test 8: Unknown retry count
# ==========================================

def test_null_retry_count():
    def action(connection):
        notification_id = insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
            status="UNDELIVERED",
            retry_count=None,
        )

        retry_count = connection.execute(
            text("""
                SELECT retry_count
                FROM dbo.notifications
                WHERE id = :id
            """),
            {"id": notification_id},
        ).scalar_one()

        assert retry_count is None

    expect_success(action)


# ==========================================
# Test 9: Negative retry count
# ==========================================

def test_negative_retry_count():
    expect_rejection(
        lambda connection: insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
            retry_count=-1,
        ),
        "CHECK constraint",
    )


# ==========================================
# Test 10: Invalid status
# ==========================================

def test_invalid_status():
    expect_rejection(
        lambda connection: insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
            status="ERROR",
        ),
        "CHECK constraint",
    )


# ==========================================
# Test 11: Invalid channel
# ==========================================

def test_invalid_channel():
    expect_rejection(
        lambda connection: insert_notification(
            connection,
            user_id,
            payment_id,
            event_id,
            channel="INVALID",
        ),
        "CHECK constraint",
    )


# ==========================================
# Test 12: Non-payment notification
# ==========================================

def test_non_payment_notification():
    def action(connection):
        notification_id = insert_notification(
            connection,
            user_id,
            None,
            None,
        )

        assert notification_id is not None

    expect_success(action)


# ==========================================
# Execute all tests
# ==========================================

print("\n===== NOTIFICATION CONSTRAINT TESTS =====")

run_test("Valid notification", test_valid_notification)

run_test(
    "Duplicate notification rejected",
    test_duplicate_notification,
)

run_test("Different channel allowed", test_different_channel)

run_test("Different event allowed", test_different_event)

run_test(
    "Wrong payment event rejected",
    test_wrong_payment_event,
)

run_test("Missing event rejected", test_missing_event)

run_test(
    "Event without payment rejected",
    test_event_without_payment,
)

run_test("NULL retry count allowed", test_null_retry_count)

run_test(
    "Negative retry count rejected",
    test_negative_retry_count,
)

run_test("Invalid status rejected", test_invalid_status)

run_test("Invalid channel rejected", test_invalid_channel)

run_test(
    "Non-payment notification allowed",
    test_non_payment_notification,
)


# ==========================================
# Verify no test records remain
# ==========================================

with engine.connect() as connection:
    final_count = connection.execute(
        text("SELECT COUNT(*) FROM dbo.notifications")
    ).scalar_one()

print("\n===== DATA PRESERVATION =====")
print("Original count:", original_count)
print("Final count:", final_count)

if original_count != final_count:
    failed += 1
    print("[FAIL] Notification count changed.")
else:
    print("[PASS] No test notification records remain.")


print("\n===== FINAL RESULTS =====")
print("Passed:", passed)
print("Failed:", failed)
print("Total constraint tests:", passed + failed)

if failed:
    raise SystemExit(1)