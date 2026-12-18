import traceback
from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.database import engine
from app.reconciliation import reconciliation_repository as repo
from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationItem,
    ReconciliationReport,
    SettlementRecord,
)

CREATED_REPORTS = []

BILLER_ID = None
PAYMENT = None
REPORT_DATE = None


def prepare():
    global BILLER_ID, PAYMENT, REPORT_DATE

    with engine.connect() as connection:
        row = connection.execute(text("""
            SELECT TOP 1
                p.id,
                p.reference,
                p.amount,
                p.state,
                s.biller_id
            FROM dbo.payments AS p
            JOIN dbo.biller_services AS s
                ON s.id = p.service_id
            JOIN dbo.users AS u
                ON u.id = p.payer_user_id
            WHERE u.phone LIKE 'TEST-%'
              AND p.state = 'COMPLETED'
              AND p.amount > 0
            ORDER BY p.id
        """)).mappings().first()

    assert row is not None, "No completed test payment found."

    BILLER_ID = row["biller_id"]

    PAYMENT = PaymentRecord(
        payment_id=row["id"],
        reference=row["reference"],
        amount=row["amount"],
        state=row["state"],
    )

    REPORT_DATE = date(2099, 1, 1)

    assert repo.get_report(
        BILLER_ID, REPORT_DATE
    ) is None, "Reserved test report date is already occupied."

    print("Test biller:", BILLER_ID)
    print("Test payment:", PAYMENT)


def make_report(items):
    return ReconciliationReport(
        biller_id=BILLER_ID,
        report_date=REPORT_DATE,
        items=items,
    )


def save(items):
    result = repo.save_report(make_report(items))

    if not result["duplicate"]:
        CREATED_REPORTS.append(result["report"]["id"])

    return result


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

    CREATED_REPORTS.clear()


def settlement(amount=None, status="SUCCESS"):
    return SettlementRecord(
        reference=PAYMENT.reference,
        amount=PAYMENT.amount if amount is None else amount,
        status=status,
    )


def matched_item():
    return ReconciliationItem(
        payment=PAYMENT,
        settlement=settlement(),
        result="MATCHED",
    )


def test_save_matched():
    result = save([matched_item()])

    assert result["success"]
    assert not result["duplicate"]

    report = result["report"]

    assert report["matched_count"] == 1
    assert report["discrepancy_count"] == 0

    items = repo.get_report_items(report["id"])

    assert len(items) == 1
    assert items[0]["result"] == "MATCHED"
    assert items[0]["payment_id"] == PAYMENT.payment_id


def test_state_mismatch():
    item = ReconciliationItem(
        payment=PAYMENT,
        settlement=settlement(status="FAILED"),
        result="STATE_MISMATCH",
    )

    result = save([item])

    assert result["report"]["matched_count"] == 0
    assert result["report"]["discrepancy_count"] == 1

    items = repo.get_report_items(result["report"]["id"])

    assert items[0]["result"] == "STATE_MISMATCH"
    assert items[0]["biller_status"] == "FAILED"
    assert items[0]["paylink_state"] == "COMPLETED"


def test_amount_mismatch():
    item = ReconciliationItem(
        payment=PAYMENT,
        settlement=settlement(
            amount=PAYMENT.amount - Decimal("0.01")
        ),
        result="AMOUNT_MISMATCH",
    )

    result = save([item])

    items = repo.get_report_items(result["report"]["id"])

    assert items[0]["result"] == "AMOUNT_MISMATCH"
    assert items[0]["biller_amount"] != items[0]["paylink_amount"]


def test_missing_in_paylink():
    item = ReconciliationItem(
        payment=None,
        settlement=SettlementRecord(
            reference="RECON-TEST-MISSING",
            amount=Decimal("100.00"),
            status="SUCCESS",
        ),
        result="MISSING_IN_PAYLINK",
    )

    result = save([item])

    items = repo.get_report_items(result["report"]["id"])

    assert items[0]["payment_id"] is None
    assert items[0]["paylink_amount"] is None
    assert items[0]["paylink_state"] is None
    assert items[0]["result"] == "MISSING_IN_PAYLINK"


def test_missing_in_biller():
    item = ReconciliationItem(
        payment=PAYMENT,
        settlement=None,
        result="MISSING_IN_BILLER",
    )

    result = save([item])

    items = repo.get_report_items(result["report"]["id"])

    assert items[0]["biller_reference"] is None
    assert items[0]["biller_amount"] is None
    assert items[0]["biller_status"] is None
    assert items[0]["result"] == "MISSING_IN_BILLER"


def test_empty_report():
    result = save([])

    report = result["report"]

    assert report["matched_count"] == 0
    assert report["discrepancy_count"] == 0
    assert repo.get_report_items(report["id"]) == []


def test_multiple_items():
    missing = ReconciliationItem(
        payment=None,
        settlement=SettlementRecord(
            reference="RECON-TEST-MISSING",
            amount=Decimal("50.00"),
            status="SUCCESS",
        ),
        result="MISSING_IN_PAYLINK",
    )

    result = save([matched_item(), missing])

    report = result["report"]

    assert report["matched_count"] == 1
    assert report["discrepancy_count"] == 1
    assert len(repo.get_report_items(report["id"])) == 2


def test_duplicate_report():
    first = save([matched_item()])
    second = save([matched_item()])

    assert not first["duplicate"]
    assert second["duplicate"]

    assert first["report"]["id"] == second["report"]["id"]

    items = repo.get_report_items(first["report"]["id"])

    assert len(items) == 1


def test_get_report():
    result = save([matched_item()])

    stored = repo.get_report(BILLER_ID, REPORT_DATE)

    assert stored is not None
    assert stored["id"] == result["report"]["id"]
    assert stored["biller_id"] == BILLER_ID
    assert stored["report_date"] == REPORT_DATE


def test_nonexistent_report():
    assert repo.get_report(BILLER_ID, REPORT_DATE) is None


def test_invalid_biller():
    report = ReconciliationReport(
        biller_id=-1,
        report_date=REPORT_DATE,
        items=[],
    )

    try:
        repo.save_report(report)
    except ValueError:
        return

    raise AssertionError("Invalid biller was accepted.")


def test_invalid_payment_rollback():
    invalid_payment = PaymentRecord(
        payment_id=-1,
        reference="INVALID-PAYMENT",
        amount=Decimal("100.00"),
        state="COMPLETED",
    )

    invalid_item = ReconciliationItem(
        payment=invalid_payment,
        settlement=None,
        result="MISSING_IN_BILLER",
    )

    try:
        save([matched_item(), invalid_item])
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid payment was accepted.")

    assert repo.get_report(BILLER_ID, REPORT_DATE) is None


def test_invalid_result_rollback():
    from sqlalchemy.exc import IntegrityError

    invalid_item = ReconciliationItem(
        payment=PAYMENT,
        settlement=settlement(),
        result="INVALID_RESULT",
    )

    try:
        save([matched_item(), invalid_item])
    except IntegrityError:
        pass
    else:
        raise AssertionError("Invalid result was accepted.")

    assert repo.get_report(BILLER_ID, REPORT_DATE) is None


def test_payment_amount_validation():
    incorrect_payment = PaymentRecord(
        payment_id=PAYMENT.payment_id,
        reference=PAYMENT.reference,
        amount=PAYMENT.amount + Decimal("1.00"),
        state=PAYMENT.state,
    )

    item = ReconciliationItem(
        payment=incorrect_payment,
        settlement=None,
        result="MISSING_IN_BILLER",
    )

    try:
        save([item])
    except ValueError:
        pass
    else:
        raise AssertionError("Incorrect payment amount accepted.")

    assert repo.get_report(BILLER_ID, REPORT_DATE) is None


def test_payment_reference_validation():
    incorrect_payment = PaymentRecord(
        payment_id=PAYMENT.payment_id,
        reference="INCORRECT-REFERENCE",
        amount=PAYMENT.amount,
        state=PAYMENT.state,
    )

    item = ReconciliationItem(
        payment=incorrect_payment,
        settlement=None,
        result="MISSING_IN_BILLER",
    )

    try:
        save([item])
    except ValueError:
        pass
    else:
        raise AssertionError("Incorrect reference accepted.")

    assert repo.get_report(BILLER_ID, REPORT_DATE) is None


def test_payment_date_filter():
    with engine.connect() as connection:
        payment_date = connection.execute(
            text("""
                SELECT CAST(created_at AS DATE)
                FROM dbo.payments
                WHERE id = :payment_id
            """),
            {"payment_id": PAYMENT.payment_id},
        ).scalar_one()

    payments = repo.get_biller_payments(
        BILLER_ID,
        payment_date,
    )

    assert any(
        payment.payment_id == PAYMENT.payment_id
        for payment in payments
    )

    assert repo.get_biller_payments(
        BILLER_ID,
        REPORT_DATE,
    ) == []


def test_payment_biller_filter():
    with engine.connect() as connection:
        payment_date = connection.execute(
            text("""
                SELECT CAST(created_at AS DATE)
                FROM dbo.payments
                WHERE id = :payment_id
            """),
            {"payment_id": PAYMENT.payment_id},
        ).scalar_one()

        other_billers = connection.execute(
            text("""
                SELECT id FROM dbo.billers
                WHERE id <> :biller_id
            """),
            {"biller_id": BILLER_ID},
        ).scalars().all()

    assert other_billers, "No other billers available."

    for other_biller in other_billers:
        payments = repo.get_biller_payments(
            other_biller,
            payment_date,
        )

        assert all(
            payment.payment_id != PAYMENT.payment_id
            for payment in payments
        )


TESTS = [
    test_save_matched,
    test_state_mismatch,
    test_amount_mismatch,
    test_missing_in_paylink,
    test_missing_in_biller,
    test_empty_report,
    test_multiple_items,
    test_duplicate_report,
    test_get_report,
    test_nonexistent_report,
    test_invalid_biller,
    test_invalid_payment_rollback,
    test_invalid_result_rollback,
    test_payment_amount_validation,
    test_payment_reference_validation,
    test_payment_date_filter,
    test_payment_biller_filter,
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

    assert repo.get_report(BILLER_ID, REPORT_DATE) is None

    print("Test report cleanup completed.")

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()