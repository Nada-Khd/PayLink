
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from smoke_payment_notifications import (
    assert_balance,
    assert_events,
    assert_hold,
    assert_ledger_count,
    assert_state,
    create_waiting_payment,
    get_notifications,
)
from sqlalchemy import text

from app.database import engine
from app.payments import payment_repository
from app.payments.resolution_repository import get_confirmed_result
from app.reconciliation import reconciliation_repository
from app.reconciliation.persistent_service import (
    PersistentReconciliationService,
)

SERVICE = PersistentReconciliationService()


def find_unused_date(biller_id):
    with engine.connect() as connection:
        for days in range(3650, 7300):
            candidate = (
                datetime.now(UTC).date()
                - timedelta(days=days)
            )

            count = connection.execute(
                text("""
                    SELECT COUNT(*)
                    FROM dbo.payments AS p
                    JOIN dbo.biller_services AS s
                        ON s.id = p.service_id
                    WHERE s.biller_id = :biller_id
                      AND p.created_at >= :start_date
                      AND p.created_at < :end_date
                """),
                {
                    "biller_id": biller_id,
                    "start_date": candidate,
                    "end_date": candidate + timedelta(days=1),
                },
            ).scalar_one()

            existing = reconciliation_repository.get_report(
                biller_id,
                candidate,
            )

            if count == 0 and existing is None:
                return candidate

    raise RuntimeError("No unused settlement date found.")


def prepare_unknown_payment():
    user_id, payment = create_waiting_payment()

    payment_id = payment["id"]

    payment_repository.mark_payment_unknown(
        payment_id,
        "Settlement integration test.",
    )

    payment = payment_repository.get_payment_context(
        payment_id
    )

    biller_id = payment["biller_id"]

    report_date = find_unused_date(biller_id)

    with engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE dbo.payments
                SET created_at = :report_date
                WHERE id = :payment_id
            """),
            {
                "report_date": report_date,
                "payment_id": payment_id,
            },
        )

    assert_state(payment_id, "UNKNOWN")
    assert_balance(user_id, "900.00", "100.00")
    assert_hold(payment_id, "ACTIVE")

    assert_ledger_count(payment_id, "HOLD", 1)
    assert_ledger_count(payment_id, "CHARGE", 0)
    assert_ledger_count(payment_id, "RELEASE", 0)

    print("Created test payment:", payment_id)
    print("Created test user:", user_id)

    return user_id, payment, report_date


def write_settlement(directory, payment, status, amount=None):
    path = Path(directory) / "settlement.csv"

    if amount is None:
        amount = payment["amount"]

    path.write_text(
        "reference,amount,status\n"
        f"{payment['reference']},{amount},{status}\n",
        encoding="utf-8",
    )

    return path


def wait_for_notifications(payment_id, expected_states):
    expected = {
        (state, channel)
        for state in expected_states
        for channel in ("SMS", "PUSH")
    }

    deadline = time.monotonic() + 60

    while time.monotonic() < deadline:
        rows = get_notifications(payment_id)

        actual = {
            (row["event_state"], row["channel"])
            for row in rows
        }

        if (
            actual == expected
            and len(rows) == len(expected)
            and all(row["status"] == "SENT" for row in rows)
        ):
            return rows

        time.sleep(1)

    raise AssertionError(
        f"Unexpected notifications: {get_notifications(payment_id)}"
    )


def verify_financial_result(user_id, payment_id, status):
    common_events = [
        "INITIATED",
        "FUNDS_HELD",
        "SENT_TO_BILLER",
        "UNKNOWN",
    ]

    assert_ledger_count(payment_id, "HOLD", 1)

    if status == "SUCCESS":
        assert_state(payment_id, "COMPLETED")
        assert_balance(user_id, "900.00", "0.00")
        assert_hold(payment_id, "CAPTURED")

        assert_ledger_count(payment_id, "CHARGE", 1)
        assert_ledger_count(payment_id, "RELEASE", 0)

        assert_events(
            payment_id,
            common_events + ["COMPLETED"],
        )

    else:
        assert_state(payment_id, "REFUNDED")
        assert_balance(user_id, "1000.00", "0.00")
        assert_hold(payment_id, "RELEASED")

        assert_ledger_count(payment_id, "CHARGE", 0)
        assert_ledger_count(payment_id, "RELEASE", 1)

        assert_events(
            payment_id,
            common_events + ["FAILED", "REFUNDED"],
        )


def test_resolution(status):
    user_id, payment, report_date = (
        prepare_unknown_payment()
    )

    payment_id = payment["id"]
    biller_id = payment["biller_id"]

    with TemporaryDirectory() as directory:
        path = write_settlement(
            directory,
            payment,
            status,
        )

        result = SERVICE.process_settlement(
            biller_id,
            report_date,
            path,
        )

        assert result["success"], result
        assert not result["duplicate"], result

        assert result["report"]["matched_count"] == 1
        assert result["report"]["discrepancy_count"] == 0

        assert len(result["items"]) == 1
        assert result["items"][0]["result"] == "MATCHED"

        confirmed = get_confirmed_result(payment_id)

        assert confirmed is not None
        assert confirmed["confirmed_biller_result"] == status
        assert confirmed["biller_result_source"] == "SETTLEMENT"

        verify_financial_result(
            user_id,
            payment_id,
            status,
        )

        expected_states = (
            ["UNKNOWN", "COMPLETED"]
            if status == "SUCCESS"
            else ["UNKNOWN", "FAILED", "REFUNDED"]
        )

        original_notifications = wait_for_notifications(
            payment_id,
            expected_states,
        )

        duplicate = SERVICE.process_settlement(
            biller_id,
            report_date,
            path,
        )

        assert duplicate["duplicate"]

        assert (
            duplicate["report"]["id"]
            == result["report"]["id"]
        )

        verify_financial_result(
            user_id,
            payment_id,
            status,
        )

        time.sleep(3)

        assert (
            get_notifications(payment_id)
            == original_notifications
        )

    print(f"PASS: Settlement {status}")
    print("PASS: Financial operations exactly once")
    print("PASS: Duplicate settlement")
    print("PASS: Notification delivery")


def test_amount_mismatch():
    user_id, payment, report_date = (
        prepare_unknown_payment()
    )

    payment_id = payment["id"]

    with TemporaryDirectory() as directory:
        path = write_settlement(
            directory,
            payment,
            "SUCCESS",
            amount="999.00",
        )

        result = SERVICE.process_settlement(
            payment["biller_id"],
            report_date,
            path,
        )

        assert result["success"]
        assert result["report"]["discrepancy_count"] == 1

        assert_state(payment_id, "UNKNOWN")
        assert_balance(user_id, "900.00", "100.00")
        assert_hold(payment_id, "ACTIVE")

        assert_ledger_count(payment_id, "CHARGE", 0)
        assert_ledger_count(payment_id, "RELEASE", 0)

        assert get_confirmed_result(payment_id) is None

        wait_for_notifications(
            payment_id,
            ["UNKNOWN"],
        )

    print("PASS: Incorrect amount prevents financial changes")

    # Resolve the test payment safely after verification.
    from app.payments.settlement_resolution import (
        resolve_from_settlement,
    )

    result = resolve_from_settlement(
        payment_id=payment_id,
        biller_id=payment["biller_id"],
        reference=payment["reference"],
        amount=payment["amount"],
        result="FAILED",
    )

    assert result["success"]

    verify_financial_result(
        user_id,
        payment_id,
        "FAILED",
    )

    print("PASS: Test wallet hold safely released")


def test_authoritative_missing_entry():
    assert os.getenv("DB_SERVER") == "db"

    user_id, payment, report_date = (
        prepare_unknown_payment()
    )

    payment_id = payment["id"]
    biller_id = payment["biller_id"]

    with TemporaryDirectory() as directory:
        path = Path(directory) / "settlement.csv"

        path.write_text(
            "reference,amount,status\n",
            encoding="utf-8",
        )

        result = SERVICE.process_settlement(
            biller_id,
            report_date,
            path,
            authoritative=True,
        )

        assert result["success"]
        assert not result["duplicate"]

        assert result["report"]["matched_count"] == 0
        assert result["report"]["discrepancy_count"] == 1

        assert len(result["items"]) == 1
        assert result["items"][0]["result"] == "MISSING_IN_BILLER"
        assert result["items"][0]["payment_id"] == payment_id
        assert result["items"][0]["paylink_state"] == "REFUNDED"

        confirmed = get_confirmed_result(payment_id)

        assert confirmed is not None
        assert confirmed["confirmed_biller_result"] == "FAILED"
        assert confirmed["biller_result_source"] == "SETTLEMENT"

        verify_financial_result(
            user_id,
            payment_id,
            "FAILED",
        )

        original_notifications = wait_for_notifications(
            payment_id,
            ["UNKNOWN", "FAILED", "REFUNDED"],
        )

        duplicate = SERVICE.process_settlement(
            biller_id,
            report_date,
            path,
            authoritative=True,
        )

        assert duplicate["duplicate"]

        assert (
            duplicate["report"]["id"]
            == result["report"]["id"]
        )

        verify_financial_result(
            user_id,
            payment_id,
            "FAILED",
        )

        time.sleep(3)

        assert (
            get_notifications(payment_id)
            == original_notifications
        )

    print("PASS: Authoritative missing entry")
    print("PASS: Wallet funds released")
    print("PASS: Missing payment discrepancy recorded")
    print("PASS: No duplicate financial operations")
    print("PASS: Notification delivery")


if __name__ == "__main__":
    assert os.getenv("DB_SERVER") == "db"

    print("\n===== SETTLEMENT SUCCESS =====")
    test_resolution("SUCCESS")

    print("\n===== SETTLEMENT FAILURE =====")
    test_resolution("FAILED")

    print("\n===== SETTLEMENT AMOUNT MISMATCH =====")
    test_amount_mismatch()

    print("\n===== AUTHORITATIVE MISSING ENTRY =====")
    test_authoritative_missing_entry()

    print("\nALL SETTLEMENT INTEGRATION TESTS PASSED!")
