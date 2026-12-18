import csv
import traceback
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import text

from app.database import engine
from app.reconciliation import reconciliation_repository as repo
from app.reconciliation.persistent_service import (
    PersistentReconciliationService,
)

SERVICE = PersistentReconciliationService()

REPORT_DATE = date(2099, 2, 1)

CREATED_PAYMENTS = []
CREATED_REPORTS = []

BILLER_ID = None
SOURCE = None


def prepare():
    global BILLER_ID, SOURCE

    with engine.connect() as connection:
        SOURCE = connection.execute(text("""
            SELECT TOP 1
                p.payer_user_id,
                p.wallet_id,
                p.service_id,
                s.biller_id
            FROM dbo.payments AS p
            JOIN dbo.biller_services AS s
                ON s.id = p.service_id
            JOIN dbo.users AS u
                ON u.id = p.payer_user_id
            WHERE u.phone LIKE 'TEST-%'
            ORDER BY p.id
        """)).mappings().first()

    assert SOURCE is not None

    BILLER_ID = SOURCE["biller_id"]

    assert repo.get_report(
        BILLER_ID, REPORT_DATE
    ) is None

    assert repo.get_biller_payments(
        BILLER_ID, REPORT_DATE
    ) == []

    print("Test biller:", BILLER_ID)
    print("Test report date:", REPORT_DATE)


def create_payment(state, amount="350.00", sent=True):

    amount = Decimal(amount)
    reference = f"RECON-{uuid4().hex}"

    with engine.begin() as connection:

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
                    state,
                    created_at,
                    updated_at
                )
                OUTPUT INSERTED.id
                VALUES (
                    :reference,
                    :key,
                    DATEADD(DAY, 1, :report_date),
                    :payer_user_id,
                    :wallet_id,
                    :service_id,
                    :amount,
                    0,
                    :amount,
                    0,
                    :state,
                    :report_date,
                    :report_date
                )
            """),
            {
                "reference": reference,
                "key": uuid4().hex,
                "report_date": REPORT_DATE,
                "payer_user_id": SOURCE["payer_user_id"],
                "wallet_id": SOURCE["wallet_id"],
                "service_id": SOURCE["service_id"],
                "amount": amount,
                "state": state,
            },
        ).scalar_one()

        states = ["INITIATED"]

        if sent:
            states.extend([
                "FUNDS_HELD",
                "SENT_TO_BILLER",
            ])

        if state == "REFUNDED":
            states.append("FAILED")

        if states[-1] != state:
            states.append(state)

        previous = None

        for current in states:

            connection.execute(
                text("""
                    INSERT INTO dbo.payment_events (
                        payment_id,
                        from_state,
                        to_state,
                        reason,
                        created_at
                    )
                    VALUES (
                        :payment_id,
                        :previous,
                        :current,
                        'Synthetic reconciliation test',
                        :report_date
                    )
                """),
                {
                    "payment_id": payment_id,
                    "previous": previous,
                    "current": current,
                    "report_date": REPORT_DATE,
                },
            )

            previous = current

    CREATED_PAYMENTS.append(payment_id)

    return {
        "id": payment_id,
        "reference": reference,
        "amount": amount,
        "state": state,
    }


def process(rows):

    with TemporaryDirectory() as directory:

        file = Path(directory) / "settlement.csv"

        with file.open(
            "w",
            encoding="utf-8",
            newline="",
        ) as stream:

            writer = csv.writer(stream)

            writer.writerow([
                "reference",
                "amount",
                "status",
            ])

            writer.writerows(rows)

        result = SERVICE.process_settlement(
            BILLER_ID,
            REPORT_DATE,
            file,
        )

    if not result["duplicate"]:
        CREATED_REPORTS.append(result["report"]["id"])

    return result


def settlement(payment, status="SUCCESS", amount=None):

    return [
        payment["reference"],
        payment["amount"] if amount is None else amount,
        status,
    ]


def payment_state(payment_id):

    with engine.connect() as connection:
        return connection.execute(
            text("""
                SELECT state
                FROM dbo.payments
                WHERE id = :payment_id
            """),
            {"payment_id": payment_id},
        ).scalar_one()


def assert_result(result, expected):

    assert result["success"]
    assert len(result["items"]) == 1

    item = result["items"][0]

    assert item["result"] == expected

    if expected == "MATCHED":
        assert result["report"]["matched_count"] == 1
        assert result["report"]["discrepancy_count"] == 0
    else:
        assert result["report"]["matched_count"] == 0
        assert result["report"]["discrepancy_count"] == 1

    return item


def test_completed_match():

    payment = create_payment("COMPLETED")

    result = process([settlement(payment)])

    assert_result(result, "MATCHED")


def test_failed_match():

    payment = create_payment("FAILED")

    result = process([
        settlement(payment, "FAILED")
    ])

    assert_result(result, "MATCHED")


def test_refunded_match():

    payment = create_payment("REFUNDED")

    result = process([
        settlement(payment, "FAILED")
    ])

    assert_result(result, "MATCHED")


def test_hard_case_7():

    payment = create_payment("FAILED")

    result = process([
        settlement(payment, "SUCCESS")
    ])

    item = assert_result(result, "STATE_MISMATCH")

    assert item["paylink_state"] == "FAILED"
    assert item["biller_status"] == "SUCCESS"

    assert payment_state(payment["id"]) == "FAILED"

    print("Hard Case 7 discrepancy detected.")


def test_refunded_hard_case_7():

    payment = create_payment("REFUNDED")

    result = process([
        settlement(payment, "SUCCESS")
    ])

    assert_result(result, "STATE_MISMATCH")

    assert payment_state(payment["id"]) == "REFUNDED"


def test_amount_mismatch():

    payment = create_payment("COMPLETED")

    result = process([
        settlement(payment, amount="300.00")
    ])

    assert_result(result, "AMOUNT_MISMATCH")


def test_missing_in_biller():

    create_payment("COMPLETED")

    result = process([])

    assert_result(result, "MISSING_IN_BILLER")


def test_missing_in_paylink():

    result = process([
        ["RECON-MISSING", "100.00", "SUCCESS"]
    ])

    assert_result(result, "MISSING_IN_PAYLINK")


def test_unknown_payment():

    payment = create_payment("UNKNOWN")

    result = process([
        settlement(payment, "SUCCESS")
    ])

    assert_result(result, "STATE_MISMATCH")

    assert payment_state(payment["id"]) == "UNKNOWN"


def test_pending_payment():

    payment = create_payment("SENT_TO_BILLER")

    result = process([
        settlement(payment, "SUCCESS")
    ])

    assert_result(result, "STATE_MISMATCH")

    assert payment_state(
        payment["id"]
    ) == "SENT_TO_BILLER"


def test_rejected_payment_excluded():

    create_payment("REJECTED", sent=False)

    result = process([])

    assert result["items"] == []
    assert result["report"]["matched_count"] == 0
    assert result["report"]["discrepancy_count"] == 0


def test_local_failure_excluded():

    create_payment("FAILED", sent=False)

    result = process([])

    assert result["items"] == []


def test_multiple_discrepancies():

    completed = create_payment("COMPLETED")
    failed = create_payment("FAILED")
    incorrect = create_payment("COMPLETED")

    create_payment("COMPLETED")

    result = process([
        settlement(completed),
        settlement(failed, "SUCCESS"),
        settlement(incorrect, amount="100.00"),
        ["RECON-MISSING", "200.00", "SUCCESS"],
    ])

    assert result["report"]["matched_count"] == 1
    assert result["report"]["discrepancy_count"] == 4

    assert len(result["items"]) == 5

    assert {
        item["result"]
        for item in result["items"]
    } == {
        "MATCHED",
        "STATE_MISMATCH",
        "AMOUNT_MISMATCH",
        "MISSING_IN_PAYLINK",
        "MISSING_IN_BILLER",
    }


def test_duplicate_report():

    payment = create_payment("COMPLETED")

    rows = [settlement(payment)]

    first = process(rows)
    second = process(rows)

    assert not first["duplicate"]
    assert second["duplicate"]

    assert (
        first["report"]["id"]
        == second["report"]["id"]
    )

    assert first["items"] == second["items"]


def test_retrieve_report():

    payment = create_payment("COMPLETED")

    result = process([settlement(payment)])

    retrieved = SERVICE.retrieve_report(
        BILLER_ID,
        REPORT_DATE,
    )

    assert retrieved["report"] == result["report"]
    assert retrieved["items"] == result["items"]


def test_invalid_settlement():

    try:
        process([
            ["RECON-INVALID", "INVALID", "SUCCESS"]
        ])
    except ValueError:
        pass
    else:
        raise AssertionError(
            "Invalid settlement was accepted."
        )

    assert repo.get_report(
        BILLER_ID,
        REPORT_DATE,
    ) is None


def test_duplicate_settlement_reference():

    try:
        process([
            ["RECON-DUPLICATE", "100.00", "SUCCESS"],
            ["RECON-DUPLICATE", "100.00", "SUCCESS"],
        ])
    except ValueError:
        pass
    else:
        raise AssertionError(
            "Duplicate settlement reference accepted."
        )

    assert repo.get_report(
        BILLER_ID,
        REPORT_DATE,
    ) is None


def test_no_wallet_side_effects():

    payment = create_payment("FAILED")

    process([settlement(payment)])

    with engine.connect() as connection:

        for table in [
            "ledger_entries",
            "payment_holds",
            "notifications",
        ]:

            count = connection.execute(
                text(f"""
                    SELECT COUNT(*)
                    FROM dbo.{table}
                    WHERE payment_id = :payment_id
                """),
                {"payment_id": payment["id"]},
            ).scalar_one()

            assert count == 0, (
                f"Unexpected records in {table}"
            )

    assert payment_state(payment["id"]) == "FAILED"


def cleanup():

    with engine.begin() as connection:

        for report_id in CREATED_REPORTS:

            connection.execute(
                text("""
                    DELETE FROM dbo.reconciliation_items
                    WHERE report_id = :report_id
                """),
                {"report_id": report_id},
            )

            connection.execute(
                text("""
                    DELETE FROM dbo.reconciliation_reports
                    WHERE id = :report_id
                """),
                {"report_id": report_id},
            )

        for payment_id in CREATED_PAYMENTS:

            connection.execute(
                text("""
                    DELETE FROM dbo.payment_events
                    WHERE payment_id = :payment_id
                """),
                {"payment_id": payment_id},
            )

            connection.execute(
                text("""
                    DELETE FROM dbo.payments
                    WHERE id = :payment_id
                """),
                {"payment_id": payment_id},
            )

    CREATED_REPORTS.clear()
    CREATED_PAYMENTS.clear()


TESTS = [
    test_completed_match,
    test_failed_match,
    test_refunded_match,
    test_hard_case_7,
    test_refunded_hard_case_7,
    test_amount_mismatch,
    test_missing_in_biller,
    test_missing_in_paylink,
    test_unknown_payment,
    test_pending_payment,
    test_rejected_payment_excluded,
    test_local_failure_excluded,
    test_multiple_discrepancies,
    test_duplicate_report,
    test_retrieve_report,
    test_invalid_settlement,
    test_duplicate_settlement_reference,
    test_no_wallet_side_effects,
]


def main():

    prepare()

    passed = 0
    failed = 0

    for test in TESTS:

        try:
            test()
            passed += 1
            print(f"PASS: {test.__name__}")

        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL: {test.__name__}")
            traceback.print_exc()

        finally:
            cleanup()

    print("\n===== FINAL RESULTS =====")
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {len(TESTS)}")

    assert repo.get_report(
        BILLER_ID,
        REPORT_DATE,
    ) is None

    assert repo.get_biller_payments(
        BILLER_ID,
        REPORT_DATE,
    ) == []

    print("Test cleanup completed.")

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()