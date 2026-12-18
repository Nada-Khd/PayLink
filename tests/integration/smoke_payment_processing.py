
import json
import traceback
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import text

from app.database import engine
from app.payments.payment_service import create_payment, pay_inquiry
from app.wallet import get_wallet_balance, top_up_wallet

passed = []
failed = []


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


def create_customer(balance="1000.00"):
    token = uuid4().hex[:12]

    with engine.begin() as connection:
        user_id = connection.execute(
            text("""
                INSERT INTO dbo.users (
                    phone, password_hash, full_name, role
                )
                OUTPUT INSERTED.id
                VALUES (
                    :phone, 'TEST_ONLY',
                    'Payment Test Customer', 'CUSTOMER'
                )
            """),
            {"phone": f"TEST-{token}"},
        ).scalar_one()

        connection.execute(
            text("""
                INSERT INTO dbo.wallets (
                    owner_user_id, wallet_type, account_code
                )
                VALUES (
                    :user_id, 'CUSTOMER', :account_code
                )
            """),
            {
                "user_id": user_id,
                "account_code": f"TEST-{token}",
            },
        )

    result = top_up_wallet(
        user_id,
        Decimal(balance),
        "CARD",
        unique_key(),
    )

    assert result["success"], result

    print("Created customer:", user_id)
    return user_id


def create_inquiry(
    user_id,
    biller_code="ELECTROCO",
    account="123456789",
    amount="300.00",
    fee="0.00",
    expired=False,
    status="OK",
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

        field_name = (
            "phone_number"
            if biller_code == "TOPUPNET"
            else "account_number"
        )

        created_offset = -30 if expired else 0
        expires_offset = -15 if expired else 15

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
                    :status,
                    DATEADD(
                        MINUTE, :created_offset,
                        SYSUTCDATETIME()
                    ),
                    DATEADD(
                        MINUTE, :expires_offset,
                        SYSUTCDATETIME()
                    )
                )
            """),
            {
                "customer_id": user_id,
                "service_id": service_id,
                "input_values": json.dumps(
                    {field_name: account}
                ),
                "amount": amount,
                "fee": fee,
                "total": amount + fee,
                "status": status,
                "created_offset": created_offset,
                "expires_offset": expires_offset,
            },
        ).scalar_one()

    print("Created inquiry:", inquiry_id)
    return inquiry_id


def assert_balance(user_id, available, held):
    result = get_wallet_balance(user_id)

    assert result["success"], result

    print("Available:", result["available_balance"])
    print("Held:", result["held_balance"])

    assert Decimal(str(result["available_balance"])) == (
        Decimal(available)
    ), result

    assert Decimal(str(result["held_balance"])) == (
        Decimal(held)
    ), result


def get_payment_row(payment_id):
    with engine.connect() as connection:
        return connection.execute(
            text("""
                SELECT *
                FROM dbo.payments
                WHERE id = :id
            """),
            {"id": payment_id},
        ).mappings().one()


def assert_state(payment_id, expected):
    payment = get_payment_row(payment_id)

    print("Payment state:", payment["state"])

    assert payment["state"] == expected, (
        f"Expected {expected}, got {payment['state']}"
    )


def assert_hold(payment_id, expected):
    with engine.connect() as connection:
        hold = connection.execute(
            text("""
                SELECT status
                FROM dbo.payment_holds
                WHERE payment_id = :id
            """),
            {"id": payment_id},
        ).scalar_one_or_none()

    print("Hold status:", hold)
    assert hold == expected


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

    print("Payment events:", states)
    assert states == expected, states


def assert_ledger_count(payment_id, entry_type, expected):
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

    print(entry_type, "ledger entries:", count)
    assert count == expected


def assert_payment_count(inquiry_id, expected):
    with engine.connect() as connection:
        count = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM dbo.payments
                WHERE inquiry_id = :id
            """),
            {"id": inquiry_id},
        ).scalar_one()

    assert count == expected


def payment_id_from(result):
    print("Result:", result)
    assert result.get("payment") is not None, result
    return result["payment"]["id"]


# ==========================================
# TEST 1: SUCCESSFUL ELECTROCO PAYMENT
# ==========================================

def successful_electroco():
    user = create_customer()
    inquiry = create_inquiry(user)

    result = pay_inquiry(user, inquiry, unique_key())
    payment_id = payment_id_from(result)

    assert result["success"], result
    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "700.00", "0.00")
    assert_hold(payment_id, "CAPTURED")

    assert_events(
        payment_id,
        [
            "INITIATED",
            "FUNDS_HELD",
            "SENT_TO_BILLER",
            "COMPLETED",
        ],
    )

    assert_ledger_count(payment_id, "HOLD", 1)
    assert_ledger_count(payment_id, "CHARGE", 1)
    assert_ledger_count(payment_id, "RELEASE", 0)


check("Successful ElectroCo payment", successful_electroco)


# ==========================================
# TEST 2: SUCCESSFUL AQUACO PAYMENT
# ==========================================

def successful_aquaco():
    user = create_customer()

    inquiry = create_inquiry(
        user,
        biller_code="AQUACO",
        account="987654321",
        amount="250.00",
    )

    result = pay_inquiry(user, inquiry, unique_key())
    payment_id = payment_id_from(result)

    assert result["success"], result
    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "750.00", "0.00")
    assert_hold(payment_id, "CAPTURED")
    assert_ledger_count(payment_id, "CHARGE", 1)


check("Successful AquaCo payment", successful_aquaco)


# ==========================================
# TEST 3: REFUSED PAYMENT
# ==========================================

def refused_payment():
    user = create_customer()

    inquiry = create_inquiry(
        user,
        biller_code="AQUACO",
        account="FAIL",
    )

    result = pay_inquiry(user, inquiry, unique_key())
    payment_id = payment_id_from(result)

    # Verify the financial operation first.
    assert_balance(user, "1000.00", "0.00")
    assert_hold(payment_id, "RELEASED")
    assert_ledger_count(payment_id, "RELEASE", 1)
    assert_ledger_count(payment_id, "CHARGE", 0)

    # Required final state according to the assignment.
    assert_state(payment_id, "REFUNDED")

    assert_events(
        payment_id,
        [
            "INITIATED",
            "FUNDS_HELD",
            "SENT_TO_BILLER",
            "FAILED",
            "REFUNDED",
        ],
    )


check("Refused payment releases funds and refunds", refused_payment)


# ==========================================
# TEST 4: TIMEOUT
# ==========================================

def timeout_payment():
    user = create_customer()

    inquiry = create_inquiry(
        user,
        account="TIMEOUT",
    )

    result = pay_inquiry(user, inquiry, unique_key())
    payment_id = payment_id_from(result)

    assert_state(payment_id, "UNKNOWN")
    assert_balance(user, "700.00", "300.00")
    assert_hold(payment_id, "ACTIVE")
    assert_ledger_count(payment_id, "CHARGE", 0)
    assert_ledger_count(payment_id, "RELEASE", 0)

    payment = get_payment_row(payment_id)

    assert payment["next_query_at"] is not None

    print("Next status query:", payment["next_query_at"])

    assert_events(
        payment_id,
        [
            "INITIATED",
            "FUNDS_HELD",
            "SENT_TO_BILLER",
            "UNKNOWN",
        ],
    )


check("Timeout retains held funds", timeout_payment)


# ==========================================
# TEST 5: INSUFFICIENT FUNDS
# ==========================================

def insufficient_funds():
    user = create_customer("100.00")
    inquiry = create_inquiry(user, amount="300.00")

    result = pay_inquiry(user, inquiry, unique_key())
    payment_id = payment_id_from(result)

    assert_state(payment_id, "REJECTED")
    assert_balance(user, "100.00", "0.00")
    assert_hold(payment_id, None)
    assert_ledger_count(payment_id, "CHARGE", 0)
    assert_ledger_count(payment_id, "HOLD", 0)


check("Insufficient funds rejects payment", insufficient_funds)


# ==========================================
# TEST 6: SAME IDEMPOTENCY KEY
# ==========================================

def duplicate_payment():
    user = create_customer()
    inquiry = create_inquiry(user)
    key = unique_key()

    first = pay_inquiry(user, inquiry, key)
    first_id = payment_id_from(first)

    assert_state(first_id, "COMPLETED")

    second = pay_inquiry(user, inquiry, key)
    second_id = payment_id_from(second)

    assert second["success"]
    assert second["duplicate"]
    assert first_id == second_id

    assert_balance(user, "700.00", "0.00")
    assert_payment_count(inquiry, 1)
    assert_ledger_count(first_id, "HOLD", 1)
    assert_ledger_count(first_id, "CHARGE", 1)


check("Duplicate payment does not double charge", duplicate_payment)


# ==========================================
# TEST 7: SAME KEY, DIFFERENT INQUIRY
# ==========================================

def conflicting_key():
    user = create_customer()
    first_inquiry = create_inquiry(user)
    second_inquiry = create_inquiry(user)
    key = unique_key()

    first = pay_inquiry(user, first_inquiry, key)
    payment_id = payment_id_from(first)

    assert_state(payment_id, "COMPLETED")

    second = pay_inquiry(user, second_inquiry, key)

    print("Conflicting request:", second)

    assert not second["success"]
    assert_balance(user, "700.00", "0.00")
    assert_payment_count(second_inquiry, 0)


check("Reject conflicting idempotency key", conflicting_key)


# ==========================================
# TEST 8: SAME INQUIRY, DIFFERENT KEY
# ==========================================

def duplicate_inquiry():
    user = create_customer()
    inquiry = create_inquiry(user)

    first = pay_inquiry(user, inquiry, unique_key())
    payment_id = payment_id_from(first)

    assert_state(payment_id, "COMPLETED")

    second = pay_inquiry(user, inquiry, unique_key())

    print("Repeated inquiry:", second)

    assert (
        not second["success"]
        or second.get("duplicate")
    )

    assert_payment_count(inquiry, 1)
    assert_balance(user, "700.00", "0.00")
    assert_ledger_count(payment_id, "CHARGE", 1)


check("Same inquiry cannot be charged twice", duplicate_inquiry)


# ==========================================
# TEST 9: EXPIRED INQUIRY
# ==========================================

def expired_inquiry():
    user = create_customer()

    inquiry = create_inquiry(user, expired=True)

    result = pay_inquiry(user, inquiry, unique_key())

    print(result)

    assert not result["success"]
    assert_payment_count(inquiry, 0)
    assert_balance(user, "1000.00", "0.00")


check("Expired inquiry rejected", expired_inquiry)


# ==========================================
# TEST 10: WRONG CUSTOMER
# ==========================================

def wrong_customer():
    owner = create_customer()
    other = create_customer()

    inquiry = create_inquiry(owner)

    result = pay_inquiry(other, inquiry, unique_key())

    print(result)

    assert not result["success"]
    assert_payment_count(inquiry, 0)
    assert_balance(owner, "1000.00", "0.00")
    assert_balance(other, "1000.00", "0.00")


check("Customer cannot pay another customer's inquiry", wrong_customer)


# ==========================================
# TEST 11: FAILED INQUIRY
# ==========================================

def failed_inquiry():
    user = create_customer()

    inquiry = create_inquiry(user, status="FAILED")

    result = pay_inquiry(user, inquiry, unique_key())

    print(result)

    assert not result["success"]
    assert_payment_count(inquiry, 0)
    assert_balance(user, "1000.00", "0.00")


check("Failed inquiry cannot be paid", failed_inquiry)


# ==========================================
# TEST 12: AMOUNT OUTSIDE SERVICE LIMIT
# ==========================================

def invalid_amount():
    user = create_customer()
    inquiry = create_inquiry(user, amount="1.00")

    result = pay_inquiry(user, inquiry, unique_key())

    print(result)

    assert not result["success"]
    assert_payment_count(inquiry, 0)
    assert_balance(user, "1000.00", "0.00")


check("Amount outside service limits rejected", invalid_amount)


# ==========================================
# TEST 13: INVALID IDEMPOTENCY KEYS
# ==========================================

def invalid_keys():
    user = create_customer()
    inquiry = create_inquiry(user)

    for key in ("", "   ", None, "X" * 151):
        result = pay_inquiry(user, inquiry, key)

        print("Invalid key:", repr(key), result)
        assert not result["success"]

    assert_payment_count(inquiry, 0)
    assert_balance(user, "1000.00", "0.00")


check("Invalid idempotency keys rejected", invalid_keys)


# ==========================================
# TEST 14: PAYMENT INCLUDING FEE
# ==========================================

def payment_with_fee():
    user = create_customer()

    inquiry = create_inquiry(
        user,
        amount="300.00",
        fee="2.50",
    )

    result = pay_inquiry(user, inquiry, unique_key())
    payment_id = payment_id_from(result)

    assert_state(payment_id, "COMPLETED")
    assert_balance(user, "697.50", "0.00")

    payment = get_payment_row(payment_id)

    assert payment["amount"] == Decimal("300.00")
    assert payment["fee"] == Decimal("2.50")
    assert payment["total"] == Decimal("302.50")

    assert_hold(payment_id, "CAPTURED")


check("Payment deducts amount plus fee", payment_with_fee)


# ==========================================
# TEST 15: PAYMENT CREATION ONLY
# ==========================================

def creation_only():
    user = create_customer()
    inquiry = create_inquiry(user)

    result = create_payment(
        user,
        inquiry,
        unique_key(),
    )

    payment_id = payment_id_from(result)

    assert result["success"]
    assert_state(payment_id, "INITIATED")
    assert_balance(user, "1000.00", "0.00")
    assert_hold(payment_id, None)

    assert_events(payment_id, ["INITIATED"])


check("Creating payment does not deduct funds", creation_only)


# ==========================================
# FINAL SUMMARY
# ==========================================

print("\n===== FINAL PAYMENT TEST SUMMARY =====")

print("Passed:", len(passed))
print("Failed:", len(failed))
print("Total:", len(passed) + len(failed))

if failed:
    print("\nFailed tests:")

    for name in failed:
        print("-", name)

    raise SystemExit(1)

print("\nALL PAYMENT PROCESSING TESTS PASSED!")
