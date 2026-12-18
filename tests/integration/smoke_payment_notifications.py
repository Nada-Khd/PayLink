import json
import os
import time
import traceback
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import httpx
from sqlalchemy import text

from app.database import engine
from app.notifications.worker import create_worker
from app.payments import payment_repository
from app.payments.payment_service import (
    create_payment,
    pay_inquiry,
)
from app.wallet import (
    get_wallet_balance,
    hold_funds,
    top_up_wallet,
)

CALLBACK_URL = "http://api:8000/callbacks/topupnet"

passed = []
failed = []
created_users = []


# ==========================================
# TEST RUNNER
# ==========================================

def check(name, function):

    print(f"\n===== {name} =====")

    try:
        function()
        passed.append(name)
        print("PASS:", name)

    except Exception as error:  # noqa: BLE001
        failed.append(name)
        print("FAIL:", name)
        print(type(error).__name__, str(error))
        traceback.print_exc()


def unique_key():
    return uuid4().hex


# ==========================================
# CUSTOMER AND INQUIRY HELPERS
# ==========================================

def create_customer(balance="1000.00"):

    token = uuid4().hex[:12]

    with engine.begin() as connection:

        user_id = connection.execute(
            text("""
                INSERT INTO dbo.users (
                    phone,
                    password_hash,
                    full_name,
                    role
                )
                OUTPUT INSERTED.id
                VALUES (
                    :phone,
                    'TEST_ONLY',
                    'Notification Integration Test',
                    'CUSTOMER'
                )
            """),
            {"phone": f"TEST-{token}"},
        ).scalar_one()

        connection.execute(
            text("""
                INSERT INTO dbo.wallets (
                    owner_user_id,
                    wallet_type,
                    account_code
                )
                VALUES (
                    :user_id,
                    'CUSTOMER',
                    :account_code
                )
            """),
            {
                "user_id": user_id,
                "account_code": f"TEST-{token}",
            },
        )

    created_users.append(user_id)

    result = top_up_wallet(
        user_id,
        Decimal(balance),
        "CARD",
        unique_key(),
    )

    assert result["success"], result

    return user_id


def create_inquiry(
    user_id,
    biller_code="ELECTROCO",
    account="123456789",
    amount="300.00",
    fee="0.00",
):

    amount = Decimal(amount)
    fee = Decimal(fee)

    with engine.begin() as connection:

        service_id = connection.execute(
            text("""
                SELECT TOP 1 s.id
                FROM dbo.biller_services s
                JOIN dbo.billers b
                    ON b.id = s.biller_id
                WHERE b.code = :code
                  AND s.is_active = 1
                ORDER BY s.id
            """),
            {"code": biller_code},
        ).scalar_one()

        field = (
            "phone_number"
            if biller_code == "TOPUPNET"
            else "account_number"
        )

        inquiry_id = connection.execute(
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
                    :amount,
                    :fee,
                    :total,
                    'OK',
                    SYSUTCDATETIME(),
                    DATEADD(
                        MINUTE, 15,
                        SYSUTCDATETIME()
                    )
                )
            """),
            {
                "customer_id": user_id,
                "service_id": service_id,
                "input_values": json.dumps(
                    {field: account}
                ),
                "amount": amount,
                "fee": fee,
                "total": amount + fee,
            },
        ).scalar_one()

    return inquiry_id


# ==========================================
# FINANCIAL ASSERTIONS
# ==========================================

def get_payment(payment_id):

    return payment_repository.get_payment_by_id(
        payment_id
    )


def payment_id_from(result):

    assert result.get("payment") is not None, result

    return result["payment"]["id"]


def assert_state(payment_id, expected):

    payment = get_payment(payment_id)

    assert payment["state"] == expected, payment


def assert_balance(user_id, available, held):

    result = get_wallet_balance(user_id)

    assert result["success"], result

    assert Decimal(
        str(result["available_balance"])
    ) == Decimal(available), result

    assert Decimal(
        str(result["held_balance"])
    ) == Decimal(held), result


def assert_hold(payment_id, expected):

    with engine.connect() as connection:

        status = connection.execute(
            text("""
                SELECT status
                FROM dbo.payment_holds
                WHERE payment_id = :id
            """),
            {"id": payment_id},
        ).scalar_one_or_none()

    assert status == expected, status


def assert_ledger_count(
    payment_id,
    entry_type,
    expected,
):

    with engine.connect() as connection:

        count = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM dbo.ledger_entries
                WHERE payment_id = :id
                  AND entry_type = :entry_type
            """),
            {
                "id": payment_id,
                "entry_type": entry_type,
            },
        ).scalar_one()

    assert count == expected, (
        entry_type,
        count,
        expected,
    )


def assert_events(payment_id, expected):

    with engine.connect() as connection:

        states = connection.execute(
            text("""
                SELECT to_state
                FROM dbo.payment_events
                WHERE payment_id = :id
                ORDER BY id
            """),
            {"id": payment_id},
        ).scalars().all()

    assert states == expected, states


# ==========================================
# NOTIFICATION ASSERTIONS
# ==========================================

def get_notifications(payment_id):

    with engine.connect() as connection:

        rows = connection.execute(
            text("""
                SELECT
                    n.id,
                    n.user_id,
                    n.payment_id,
                    n.payment_event_id,
                    n.channel,
                    n.message,
                    n.status,
                    n.retry_count,
                    e.to_state AS event_state
                FROM dbo.notifications n
                LEFT JOIN dbo.payment_events e
                    ON e.id = n.payment_event_id
                WHERE n.payment_id = :payment_id
                ORDER BY n.id
            """),
            {"payment_id": payment_id},
        ).mappings().all()

    return [dict(row) for row in rows]


def get_tasks(payment_id):
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(text("""
            SELECT o.*, e.to_state AS event_state
            FROM dbo.event_outbox o
            JOIN dbo.payment_events e ON e.id = o.payment_event_id
            WHERE e.payment_id = :payment_id
              AND o.consumer = 'NOTIFICATIONS'
            ORDER BY e.id
        """), {"payment_id": payment_id}).mappings().all()]


def wait_for_notifications(payment_id, expected_states, mode="success", timeout=60):
    with patch.dict(os.environ, {"PAYLINK_SMS_MODE": mode}):
        worker = create_worker()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            tasks = get_tasks(payment_id)
            assert not any(t["status"] == "DEAD_LETTER" for t in tasks), tasks
            if (len(tasks) == len(expected_states)
                    and all(t["status"] == "PROCESSED" for t in tasks)):
                return tasks
            if not worker.process_once():
                time.sleep(0.25)
    raise AssertionError(f"Notification timeout: {get_tasks(payment_id)}")


def assert_notifications(payment_id, expected_states, status="SENT", retries=0,
                         mode="success"):
    if not expected_states:
        assert get_tasks(payment_id) == []
        assert get_notifications(payment_id) == []
        return []

    tasks = wait_for_notifications(payment_id, expected_states, mode)
    assert [t["event_state"] for t in tasks] == expected_states, tasks
    rows = get_notifications(payment_id)
    payment = get_payment(payment_id)
    assert len(rows) == 2 * len(expected_states), rows
    for task in tasks:
        event_rows = [r for r in rows
                      if r["payment_event_id"] == task["payment_event_id"]]
        assert len(event_rows) == 2, event_rows
        assert {r["channel"] for r in event_rows} == {"SMS", "PUSH"}
        for row in event_rows:
            assert row["event_state"] == task["event_state"]
            assert row["payment_id"] == payment_id
            assert row["user_id"] == payment["payer_user_id"]
            assert row["status"] == (status if row["channel"] == "SMS" else "SENT"), row
            assert row["retry_count"] == (retries if row["channel"] == "SMS" else 0), row
            assert row["message"].strip()
            assert payment["reference"] in row["message"], row
            print(row["event_state"], row["channel"], row["status"], row["retry_count"])
    return rows


def assert_unchanged_notifications(payment_id, original):
    states = list(dict.fromkeys(row["event_state"] for row in original))
    assert assert_notifications(payment_id, states) == original


# ==========================================
# CALLBACK HELPERS
# ==========================================

def create_waiting_payment():

    user = create_customer()

    inquiry = create_inquiry(
        user,
        biller_code="TOPUPNET",
        account="01012345678",
        amount="100.00",
    )

    result = create_payment(
        user,
        inquiry,
        unique_key(),
    )

    assert result["success"], result

    payment_id = payment_id_from(result)

    held = hold_funds(payment_id)

    assert held["success"], held

    payment_repository.transition_payment(
        payment_id,
        "FUNDS_HELD",
        "Test funds held.",
    )

    payment_repository.transition_payment(
        payment_id,
        "SENT_TO_BILLER",
        "Test awaiting callback.",
    )

    assert_notifications(payment_id, [])

    return user, get_payment(payment_id)


def send_callback(
    payment,
    status="SUCCESS",
    external_reference=None,
):

    response = httpx.post(
        CALLBACK_URL,
        headers={"X-TopUpNet-Secret": os.environ["TOPUPNET_CALLBACK_SECRET"]},
        json={
            "externalReference": (
                external_reference
                or f"TEST-{unique_key()}"
            ),
            "clientReference": payment["reference"],
            "status": status,
        },
        timeout=20,
    )

    assert response.status_code == 200, response.text

    result = response.json()["result"]

    assert result["success"], result

    return result


def get_callbacks(payment_id):

    with engine.connect() as connection:

        return connection.execute(
            text("""
                SELECT *
                FROM dbo.biller_callbacks
                WHERE payment_id = :id
            """),
            {"id": payment_id},
        ).mappings().all()


def wait_for_async_result(payment_id, timeout=30):

    deadline = time.monotonic() + timeout

    worker = create_worker()
    while time.monotonic() < deadline:

        worker.process_once()
        payment = get_payment(payment_id)
        notifications = get_notifications(payment_id)
        callbacks = get_callbacks(payment_id)

        if (
            payment["state"] == "COMPLETED"
            and len(notifications) == 2
            and all(row["status"] == "SENT" for row in notifications)
            and any(
                row["is_duplicate"]
                for row in callbacks
            )
        ):
            return

        time.sleep(0.25)

    raise AssertionError(
        "Asynchronous payment, notification "
        "or duplicate callback did not finish."
    )


# ==========================================
# TEST 1: ELECTROCO SUCCESS
# ==========================================

def electroco_success():

    user = create_customer()
    inquiry = create_inquiry(user)

    result = pay_inquiry(
        user, inquiry, unique_key()
    )

    assert result["success"], result

    payment_id = payment_id_from(result)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")
    assert_hold(payment_id, "CAPTURED")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_notifications(
        payment_id,
        ["COMPLETED"],
    )


# ==========================================
# TEST 2: AQUACO SUCCESS
# ==========================================

def aquaco_success():

    user = create_customer()

    inquiry = create_inquiry(
        user,
        biller_code="AQUACO",
        account="987654321",
        amount="250.00",
    )

    result = pay_inquiry(
        user, inquiry, unique_key()
    )

    assert result["success"], result

    payment_id = payment_id_from(result)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "750.00", "0.00")
    assert_hold(payment_id, "CAPTURED")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_notifications(
        payment_id,
        ["COMPLETED"],
    )


# ==========================================
# TEST 3: AQUACO REFUSAL
# ==========================================

def aquaco_refusal():

    user = create_customer()

    inquiry = create_inquiry(
        user,
        biller_code="AQUACO",
        account="FAIL",
        fee="2.50",
    )

    result = pay_inquiry(
        user, inquiry, unique_key()
    )

    payment_id = payment_id_from(result)

    assert_state(payment_id, "REFUNDED")
    assert_balance(user, "1000.00", "0.00")
    assert_hold(payment_id, "RELEASED")

    assert_ledger_count(payment_id, "RELEASE", 1)
    assert_ledger_count(payment_id, "CHARGE", 0)

    rows = assert_notifications(
        payment_id,
        ["FAILED", "REFUNDED"],
    )

    assert all("302.50" in row["message"] for row in rows
               if row["event_state"] == "REFUNDED")


# ==========================================
# TEST 4: ELECTROCO TIMEOUT
# ==========================================

def electroco_timeout():

    user = create_customer()

    inquiry = create_inquiry(
        user,
        account="TIMEOUT",
    )

    result = pay_inquiry(
        user, inquiry, unique_key()
    )

    payment_id = payment_id_from(result)

    assert_state(payment_id, "UNKNOWN")
    assert_balance(user, "700.00", "300.00")
    assert_hold(payment_id, "ACTIVE")

    assert_ledger_count(payment_id, "CHARGE", 0)
    assert_ledger_count(payment_id, "RELEASE", 0)

    assert get_payment(
        payment_id
    )["next_query_at"] is not None

    assert_notifications(
        payment_id,
        ["UNKNOWN"],
    )


# ==========================================
# TEST 5: INSUFFICIENT FUNDS
# ==========================================

def insufficient_funds():

    user = create_customer("100.00")
    inquiry = create_inquiry(user)

    result = pay_inquiry(
        user, inquiry, unique_key()
    )

    payment_id = payment_id_from(result)

    assert_state(payment_id, "REJECTED")
    assert_balance(user, "100.00", "0.00")
    assert_hold(payment_id, None)

    assert_ledger_count(payment_id, "CHARGE", 0)
    assert_ledger_count(payment_id, "HOLD", 0)

    assert_notifications(
        payment_id,
        ["REJECTED"],
    )


# ==========================================
# TEST 6: DUPLICATE PAYMENT
# ==========================================

def duplicate_payment():

    user = create_customer()
    inquiry = create_inquiry(user)
    key = unique_key()

    first = pay_inquiry(user, inquiry, key)
    payment_id = payment_id_from(first)

    original = assert_notifications(
        payment_id,
        ["COMPLETED"],
    )

    second = pay_inquiry(user, inquiry, key)

    assert second["success"], second
    assert second["duplicate"], second

    assert payment_id_from(second) == payment_id

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_unchanged_notifications(payment_id, original)


# ==========================================
# TEST 7: PAYMENT CREATION ONLY
# ==========================================

def creation_only():

    user = create_customer()
    inquiry = create_inquiry(user)

    result = create_payment(
        user, inquiry, unique_key()
    )

    assert result["success"], result

    payment_id = payment_id_from(result)

    assert_state(payment_id, "INITIATED")
    assert_balance(user, "1000.00", "0.00")
    assert_hold(payment_id, None)

    assert_events(payment_id, ["INITIATED"])

    assert_notifications(payment_id, [])


# ==========================================
# TEST 8: REAL ASYNCHRONOUS PAYMENT
# ==========================================

def real_async_payment():

    user = create_customer()

    inquiry = create_inquiry(
        user,
        biller_code="TOPUPNET",
        account="01012345678",
        amount="100.00",
    )

    result = pay_inquiry(
        user, inquiry, unique_key()
    )

    assert result["success"], result

    payment_id = payment_id_from(result)

    assert_state(payment_id, "SENT_TO_BILLER")
    assert_balance(user, "900.00", "100.00")

    assert_notifications(payment_id, [])

    wait_for_async_result(payment_id)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "900.00", "0.00")
    assert_hold(payment_id, "CAPTURED")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_notifications(
        payment_id,
        ["COMPLETED"],
    )

    callbacks = get_callbacks(payment_id)

    assert len(callbacks) == 1
    assert callbacks[0]["is_duplicate"]


# ==========================================
# TEST 9: DUPLICATE SUCCESS CALLBACK
# ==========================================

def duplicate_success_callback():

    user, payment = create_waiting_payment()
    payment_id = payment["id"]

    reference = f"TEST-{unique_key()}"

    send_callback(
        payment,
        external_reference=reference,
    )

    original = assert_notifications(
        payment_id,
        ["COMPLETED"],
    )

    second = send_callback(
        payment,
        external_reference=reference,
    )

    assert second["duplicate"], second

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "900.00", "0.00")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_unchanged_notifications(payment_id, original)


# ==========================================
# TEST 10: FAILED CALLBACK
# ==========================================

def failed_callback():

    user, payment = create_waiting_payment()
    payment_id = payment["id"]

    send_callback(
        payment,
        status="FAILED",
    )

    assert_state(payment_id, "REFUNDED")
    assert_balance(user, "1000.00", "0.00")
    assert_hold(payment_id, "RELEASED")

    assert_ledger_count(payment_id, "RELEASE", 1)
    assert_ledger_count(payment_id, "CHARGE", 0)

    assert_notifications(
        payment_id,
        ["FAILED", "REFUNDED"],
    )


# ==========================================
# TEST 11: DUPLICATE FAILED CALLBACK
# ==========================================

def duplicate_failed_callback():

    user, payment = create_waiting_payment()
    payment_id = payment["id"]

    reference = f"TEST-{unique_key()}"

    send_callback(
        payment,
        status="FAILED",
        external_reference=reference,
    )

    original = assert_notifications(
        payment_id,
        ["FAILED", "REFUNDED"],
    )

    second = send_callback(
        payment,
        status="FAILED",
        external_reference=reference,
    )

    assert second["duplicate"], second

    assert_state(payment_id, "REFUNDED")
    assert_balance(user, "1000.00", "0.00")

    assert_ledger_count(payment_id, "RELEASE", 1)

    assert_unchanged_notifications(payment_id, original)


# ==========================================
# TEST 12: REPEATED UNKNOWN STATE
# ==========================================

def repeated_unknown():

    user, payment = create_waiting_payment()
    payment_id = payment["id"]

    payment_repository.mark_payment_unknown(
        payment_id,
        "Initial uncertain result.",
    )

    original = assert_notifications(
        payment_id,
        ["UNKNOWN"],
    )

    payment_repository.mark_payment_unknown(
        payment_id,
        "Still uncertain.",
    )

    assert_state(payment_id, "UNKNOWN")
    assert_balance(user, "900.00", "100.00")
    assert_hold(payment_id, "ACTIVE")

    assert_events(
        payment_id,
        [
            "INITIATED",
            "FUNDS_HELD",
            "SENT_TO_BILLER",
            "UNKNOWN",
        ],
    )

    assert_unchanged_notifications(payment_id, original)


# ==========================================
# TEST 13: REPEATED COMPLETED STATE
# ==========================================

def repeated_completed():

    user = create_customer()
    inquiry = create_inquiry(user)

    result = pay_inquiry(
        user, inquiry, unique_key()
    )

    payment_id = payment_id_from(result)

    original = assert_notifications(
        payment_id,
        ["COMPLETED"],
    )

    payment_repository.transition_payment(
        payment_id,
        "COMPLETED",
        "Repeated completion.",
    )

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_events(
        payment_id,
        [
            "INITIATED",
            "FUNDS_HELD",
            "SENT_TO_BILLER",
            "COMPLETED",
        ],
    )

    assert_unchanged_notifications(payment_id, original)


# ==========================================
# TEST 14: SMS PROVIDER OUTAGE
# ==========================================

def sms_outage():

    user = create_customer()
    inquiry = create_inquiry(user)

    with patch.dict(
        os.environ,
        {"PAYLINK_SMS_MODE": "failure"},
    ):

        result = pay_inquiry(
            user, inquiry, unique_key()
        )

    assert result["success"], result

    payment_id = payment_id_from(result)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")
    assert_hold(payment_id, "CAPTURED")

    assert_ledger_count(payment_id, "CHARGE", 1)
    assert_ledger_count(payment_id, "RELEASE", 0)

    assert_notifications(
        payment_id,
        ["COMPLETED"],
        status="UNDELIVERED",
        retries=3,
        mode="failure",
    )


# ==========================================
# TEST 15: SMS PROVIDER TIMEOUT
# ==========================================

def sms_timeout():

    user = create_customer()
    inquiry = create_inquiry(user)

    with patch.dict(
        os.environ,
        {"PAYLINK_SMS_MODE": "timeout"},
    ):

        result = pay_inquiry(
            user, inquiry, unique_key()
        )

    assert result["success"], result

    payment_id = payment_id_from(result)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")
    assert_hold(payment_id, "CAPTURED")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_notifications(
        payment_id,
        ["COMPLETED"],
        status="UNDELIVERED",
        retries=3,
        mode="timeout",
    )


# ==========================================
# TEST 16: NOTIFICATIONS DISABLED
# ==========================================

def notifications_disabled():

    user = create_customer()
    inquiry = create_inquiry(user)

    with patch.dict(
        os.environ,
        {"PAYLINK_NOTIFICATIONS_ENABLED": "false"},
    ):

        result = pay_inquiry(
            user, inquiry, unique_key()
        )

    assert result["success"], result

    payment_id = payment_id_from(result)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")

    assert_ledger_count(payment_id, "CHARGE", 1)

    assert_notifications(payment_id, [])


# ==========================================
# TEST 17: DISPATCHER FAILURE
# ==========================================

def dispatcher_failure():
    user = create_customer()
    inquiry = create_inquiry(user)
    result = pay_inquiry(user, inquiry, unique_key())
    assert result["success"], result
    payment_id = payment_id_from(result)
    tasks = get_tasks(payment_id)
    assert len(tasks) == 1 and tasks[0]["status"] == "PENDING", tasks
    worker = create_worker()
    with patch.object(worker, "handler", side_effect=RuntimeError("Simulated worker failure")) as handler:
        assert worker.process_once()
        handler.assert_called_once_with(tasks[0]["payment_event_id"])
    tasks = get_tasks(payment_id)
    assert len(tasks) == 1 and tasks[0]["status"] == "PENDING", tasks
    assert tasks[0]["attempt_count"] == 1 and tasks[0]["last_error"], tasks
    assert get_notifications(payment_id) == []
    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")
    assert_hold(payment_id, "CAPTURED")
    assert_ledger_count(payment_id, "CHARGE", 1)
    assert_events(payment_id, ["INITIATED", "FUNDS_HELD", "SENT_TO_BILLER", "COMPLETED"])
    assert_notifications(payment_id, ["COMPLETED"])
    assert get_tasks(payment_id)[0]["attempt_count"] == 2
    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")
    assert_ledger_count(payment_id, "CHARGE", 1)


# ==========================================
# RUN ALL TESTS
# ==========================================

if __name__ == "__main__":

    assert os.getenv("DB_SERVER") == "db", (
        "Run this inside the isolated API container."
    )

    assert os.getenv(
        "PAYLINK_NOTIFICATIONS_ENABLED"
    ) == "true", (
        "Automatic notifications are not enabled."
    )

    assert os.getenv(
        "PAYLINK_SMS_MODE"
    ) == "success", (
        "The baseline SMS mode must be success."
    )

    with engine.connect() as connection:
        unfinished = connection.execute(text("""
            SELECT COUNT(*) FROM dbo.event_outbox
            WHERE consumer = 'NOTIFICATIONS' AND status <> 'PROCESSED'
        """)).scalar_one()
    assert unfinished == 0, "Drain existing notification tasks before running."
    print("Notification integration tests starting (external worker must be stopped).")

    check("ElectroCo success", electroco_success)

    check("AquaCo success", aquaco_success)

    check("AquaCo refusal and refund", aquaco_refusal)

    check("ElectroCo timeout", electroco_timeout)

    check("Insufficient funds", insufficient_funds)

    check("Duplicate payment", duplicate_payment)

    check("Payment creation only", creation_only)

    check("Real asynchronous payment", real_async_payment)

    check("Duplicate success callback", duplicate_success_callback)

    check("Failed callback", failed_callback)

    check("Duplicate failed callback", duplicate_failed_callback)

    check("Repeated UNKNOWN state", repeated_unknown)

    check("Repeated COMPLETED state", repeated_completed)

    check("SMS provider outage", sms_outage)

    check("SMS provider timeout", sms_timeout)

    check("Notifications disabled", notifications_disabled)

    check("Worker failure isolation and recovery", dispatcher_failure)

    print("\n===== FINAL NOTIFICATION TEST SUMMARY =====")

    print("Passed:", len(passed))
    print("Failed:", len(failed))
    print("Total:", len(passed) + len(failed))

    print("Created test users:", created_users)

    if failed:

        print("\nFailed tests:")

        for name in failed:
            print("-", name)

        raise SystemExit(1)

    print("\nALL NOTIFICATION INTEGRATION TESTS PASSED!")
