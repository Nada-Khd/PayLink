import traceback
from unittest.mock import Mock, patch

from sqlalchemy import text

from app.database import engine
from app.notifications import notification_repository as repo
from app.notifications.channels import SMSChannel
from app.notifications.persistent_service import (
    PersistentNotificationService,
)
from app.notifications.service import NotificationService
from app.notifications.worker import create_worker

CREATED_EVENT_IDS = []


def get_test_event():
    with engine.connect() as connection:
        event_id = connection.execute(
            text("""
                SELECT TOP 1 e.id
                FROM dbo.payment_events AS e
                INNER JOIN dbo.payments AS p
                    ON p.id = e.payment_id
                INNER JOIN dbo.users AS u
                    ON u.id = p.payer_user_id
                WHERE e.to_state = 'COMPLETED'
                  AND u.phone LIKE 'TEST-%'
                  AND NOT EXISTS (
                      SELECT 1
                      FROM dbo.notifications AS n
                      WHERE n.payment_event_id = e.id
                  )
                  AND NOT EXISTS (
                      SELECT 1
                      FROM dbo.event_outbox AS o
                      WHERE o.payment_event_id = e.id
                  )
                ORDER BY e.id DESC
            """)
        ).scalar_one_or_none()

    assert event_id is not None, (
        "No suitable test event available."
    )

    CREATED_EVENT_IDS.append(event_id)

    return event_id


def create_service(provider):
    return PersistentNotificationService(
        NotificationService(
            channels={
                "SMS": SMSChannel(provider),
            }
        )
    )


def get_notifications(event_id):
    with engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT *
                FROM dbo.notifications
                WHERE payment_event_id = :event_id
                ORDER BY id
            """),
            {"event_id": event_id},
        ).mappings().all()

    return [dict(row) for row in rows]


def cleanup_event(event_id):
    with engine.begin() as connection:
        connection.execute(
            text("""
                DELETE FROM dbo.notifications
                WHERE payment_event_id = :event_id
            """),
            {"event_id": event_id},
        )


# TEST 1

def test_normal_delivery():
    event_id = get_test_event()

    provider = Mock(return_value=True)
    service = create_service(provider)

    result = service.process_event(
        event_id,
        recover_pending=True,
    )

    assert result["success"]

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "SENT"
    assert rows[0]["retry_count"] == 0

    assert provider.call_count == 1


# TEST 2

def test_duplicate_sent_notification():
    event_id = get_test_event()

    provider = Mock(return_value=True)
    service = create_service(provider)

    service.process_event(
        event_id,
        recover_pending=True,
    )

    service.process_event(
        event_id,
        recover_pending=True,
    )

    assert provider.call_count == 1

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "SENT"


# TEST 3

def test_recovery_before_provider_call():
    event_id = get_test_event()

    provider = Mock(return_value=True)
    service = create_service(provider)

    original_create = repo.create_notification

    def register_then_fail(*args, **kwargs):
        original_create(*args, **kwargs)

        raise RuntimeError(
            "Interrupted after registration."
        )

    with patch.object(
        repo,
        "create_notification",
        side_effect=register_then_fail,
    ):
        try:
            service.process_event(
                event_id,
                recover_pending=True,
            )

        except RuntimeError:
            pass

        else:
            raise AssertionError(
                "Expected interruption."
            )

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "PENDING"
    assert provider.call_count == 0

    service.process_event(
        event_id,
        recover_pending=True,
    )

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "SENT"
    assert provider.call_count == 1


# TEST 4

def test_recovery_after_provider_call():
    event_id = get_test_event()

    provider = Mock(return_value=True)
    service = create_service(provider)

    with patch.object(
        repo,
        "update_delivery_result",
        side_effect=RuntimeError(
            "Interrupted before result persistence."
        ),
    ):
        try:
            service.process_event(
                event_id,
                recover_pending=True,
            )

        except RuntimeError:
            pass

        else:
            raise AssertionError(
                "Expected interruption."
            )

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "PENDING"
    assert provider.call_count == 1

    service.process_event(
        event_id,
        recover_pending=True,
    )

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "SENT"

    # Without provider idempotency, another
    # delivery attempt is necessary.
    assert provider.call_count == 2


# TEST 5

def test_undelivered_is_terminal():
    event_id = get_test_event()

    provider = Mock(return_value=False)
    service = create_service(provider)

    service.process_event(
        event_id,
        recover_pending=True,
    )

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "UNDELIVERED"
    assert rows[0]["retry_count"] == 3
    assert provider.call_count == 4

    service.process_event(
        event_id,
        recover_pending=True,
    )

    assert provider.call_count == 4


# TEST 6

def test_timeout_is_terminal():
    event_id = get_test_event()

    provider = Mock(
        side_effect=TimeoutError
    )

    service = create_service(provider)

    service.process_event(
        event_id,
        recover_pending=True,
    )

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "UNDELIVERED"
    assert rows[0]["retry_count"] == 3
    assert provider.call_count == 4


# TEST 7

def test_unexpected_provider_error():
    event_id = get_test_event()

    provider = Mock(
        side_effect=RuntimeError(
            "Unexpected provider failure."
        )
    )

    service = create_service(provider)

    service.process_event(
        event_id,
        recover_pending=True,
    )

    rows = get_notifications(event_id)

    assert len(rows) == 1
    assert rows[0]["status"] == "UNDELIVERED"
    assert rows[0]["retry_count"] is None


# TEST 8

def test_worker_handler_success():
    event_id = get_test_event()

    provider = Mock(return_value=True)
    push_provider = Mock(return_value=True)

    with (
        patch(
            "app.notifications.worker.mock_sms_provider",
            provider,
        ),
        patch(
            "app.notifications.worker.mock_push_provider",
            push_provider,
        ),
    ):
        worker = create_worker()
        worker.handler(event_id)

    rows = get_notifications(event_id)

    assert len(rows) == 2

    channels = {
        row["channel"]: row
        for row in rows
    }

    assert set(channels) == {"SMS", "PUSH"}

    for row in rows:
        assert row["status"] == "SENT"
        assert row["retry_count"] == 0

    assert provider.call_count == 1
    assert push_provider.call_count == 1


# TEST 9

def test_worker_handler_undelivered():
    event_id = get_test_event()

    provider = Mock(return_value=False)
    push_provider = Mock(return_value=True)

    with (
        patch(
            "app.notifications.worker.mock_sms_provider",
            provider,
        ),
        patch(
            "app.notifications.worker.mock_push_provider",
            push_provider,
        ),
    ):
        worker = create_worker()
        worker.handler(event_id)

    rows = get_notifications(event_id)

    assert len(rows) == 2

    channels = {
        row["channel"]: row
        for row in rows
    }

    assert set(channels) == {"SMS", "PUSH"}

    assert channels["SMS"]["status"] == "UNDELIVERED"
    assert channels["SMS"]["retry_count"] == 3

    assert channels["PUSH"]["status"] == "SENT"
    assert channels["PUSH"]["retry_count"] == 0

    assert provider.call_count == 4
    assert push_provider.call_count == 1


# TEST 10

def test_worker_handler_database_failure():
    event_id = get_test_event()

    provider = Mock(return_value=True)

    with (
        patch(
            "app.notifications.worker.mock_sms_provider",
            provider,
        ),
        patch.object(
            repo,
            "get_payment_event",
            side_effect=RuntimeError(
                "Database unavailable."
            ),
        ),
    ):
        worker = create_worker()

        try:
            worker.handler(event_id)

        except RuntimeError:
            pass

        else:
            raise AssertionError(
                "Expected database error."
            )

    assert provider.call_count == 0
    assert get_notifications(event_id) == []


def main():
    tests = [
        test_normal_delivery,
        test_duplicate_sent_notification,
        test_recovery_before_provider_call,
        test_recovery_after_provider_call,
        test_undelivered_is_terminal,
        test_timeout_is_terminal,
        test_unexpected_provider_error,
        test_worker_handler_success,
        test_worker_handler_undelivered,
        test_worker_handler_database_failure,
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

        finally:
            for event_id in CREATED_EVENT_IDS:
                cleanup_event(event_id)

            CREATED_EVENT_IDS.clear()

    print("\n===== FINAL RESULTS =====")
    print("Passed:", passed)
    print("Failed:", failed)
    print("Total:", len(tests))

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()