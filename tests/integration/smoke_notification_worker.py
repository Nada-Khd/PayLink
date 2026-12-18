import os
import time

from smoke_payment_notifications import (
    assert_balance,
    assert_hold,
    assert_ledger_count,
    assert_state,
    create_customer,
    create_inquiry,
    get_notifications,
    pay_inquiry,
    payment_id_from,
    unique_key,
)


def wait_for_notifications(
    payment_id,
    expected_states,
    sms_failure=False,
    timeout=60,
):
    expected = {
        (state, channel)
        for state in expected_states
        for channel in ("SMS", "PUSH")
    }

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        rows = get_notifications(payment_id)

        actual = {
            (row["event_state"], row["channel"])
            for row in rows
        }

        if (
            actual == expected
            and len(rows) == len(expected)
            and all(
                row["status"] in ("SENT", "UNDELIVERED")
                for row in rows
            )
        ):
            for row in rows:
                failed = (
                    sms_failure
                    and row["channel"] == "SMS"
                )

                expected_status = (
                    "UNDELIVERED" if failed else "SENT"
                )

                expected_retries = 3 if failed else 0

                assert row["status"] == expected_status, row
                assert row["retry_count"] == expected_retries, row
                assert row["message"].strip(), row
                assert row["payment_event_id"] is not None, row

                print(
                    row["event_state"],
                    row["channel"],
                    row["status"],
                    "Retries:",
                    row["retry_count"],
                )

            return rows

        time.sleep(0.5)

    raise AssertionError(
        f"Unexpected notifications for payment "
        f"{payment_id}: {get_notifications(payment_id)}"
    )


def successful_payment(sms_failure=False):
    user = create_customer()
    inquiry = create_inquiry(user)

    result = pay_inquiry(
        user,
        inquiry,
        unique_key(),
    )

    assert result["success"], result

    payment_id = payment_id_from(result)

    print("Payment ID:", payment_id)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")
    assert_hold(payment_id, "CAPTURED")
    assert_ledger_count(payment_id, "CHARGE", 1)
    assert_ledger_count(payment_id, "RELEASE", 0)

    wait_for_notifications(
        payment_id,
        ["COMPLETED"],
        sms_failure=sms_failure,
    )

    print("PASS: Successful payment")


def failed_payment(sms_failure=False):
    user = create_customer()

    inquiry = create_inquiry(
        user,
        biller_code="AQUACO",
        account="FAIL",
        fee="2.50",
    )

    result = pay_inquiry(
        user,
        inquiry,
        unique_key(),
    )

    payment_id = payment_id_from(result)

    print("Payment ID:", payment_id)

    assert_state(payment_id, "REFUNDED")
    assert_balance(user, "1000.00", "0.00")
    assert_hold(payment_id, "RELEASED")
    assert_ledger_count(payment_id, "RELEASE", 1)
    assert_ledger_count(payment_id, "CHARGE", 0)

    wait_for_notifications(
        payment_id,
        ["FAILED", "REFUNDED"], sms_failure=sms_failure,
    )

    print("PASS: Failed payment and refund")


if __name__ == "__main__":
    assert os.getenv("DB_SERVER") == "db", (
        "Run inside the isolated API container."
    )

    mode = os.getenv("NOTIFICATION_TEST_MODE", "success")

    assert mode in ("success", "failure"), mode

    if mode == "failure":
        print("===== SMS OUTAGE TEST =====")
        successful_payment(sms_failure=True)
        failed_payment(sms_failure=True)
    else:
        print("===== NORMAL DELIVERY TEST =====")
        successful_payment()
        failed_payment()

    print("\nALL NOTIFICATION WORKER TESTS PASSED")