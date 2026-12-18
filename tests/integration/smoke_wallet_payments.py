
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from sqlalchemy import text

from app.database import engine
from app.wallet import (
    capture_held_funds,
    get_wallet_balance,
    get_wallet_transactions,
    hold_funds,
    release_funds,
    top_up_wallet,
)

test_id = uuid4().hex[:12]


# ==========================================
# 1. HELPER FUNCTIONS
# ==========================================

def check_balance(user_id, available, held):
    balance = get_wallet_balance(user_id)

    print("Balance:", balance)

    assert balance["success"] is True, balance
    assert balance["available_balance"] == Decimal(available)
    assert balance["held_balance"] == Decimal(held)


def check_result(result, success=True, duplicate=None):
    print("Result:", result)

    assert result["success"] is success, result

    if duplicate is not None:
        assert result["duplicate"] is duplicate, result


def create_customer(suffix):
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
                    'Wallet Test Customer',
                    'CUSTOMER'
                )
            """),
            {"phone": f"T-{test_id}-{suffix}"}
        ).scalar_one()

        wallet_id = connection.execute(
            text("""
                INSERT INTO dbo.wallets (
                    owner_user_id,
                    wallet_type,
                    account_code
                )
                OUTPUT INSERTED.id
                VALUES (
                    :user_id,
                    'CUSTOMER',
                    :account_code
                )
            """),
            {
                "user_id": user_id,
                "account_code": f"TEST-{test_id}-{suffix}"
            }
        ).scalar_one()

    return user_id, wallet_id


def create_payment(user_id, wallet_id, total):

    reference = f"TEST-PAY-{uuid4().hex}"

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
                    state
                )
                OUTPUT INSERTED.id
                VALUES (
                    :reference,
                    :idempotency_key,
                    DATEADD(HOUR, 24, SYSUTCDATETIME()),
                    :user_id,
                    :wallet_id,
                    :service_id,
                    :amount,
                    0,
                    :total,
                    'INITIATED'
                )
            """),
            {
                "reference": reference,
                "idempotency_key": reference,
                "user_id": user_id,
                "wallet_id": wallet_id,
                "service_id": service_id,
                "amount": Decimal(total),
                "total": Decimal(total)
            }
        ).scalar_one()

    return payment_id


def check_hold_status(payment_id, expected_status):

    with engine.connect() as connection:

        status = connection.execute(
            text("""
                SELECT status
                FROM dbo.payment_holds
                WHERE payment_id = :payment_id
            """),
            {"payment_id": payment_id}
        ).scalar_one_or_none()

    print("Hold status:", status)

    assert status == expected_status


# ==========================================
# 2. CREATE TEST DATA
# ==========================================

print("\n--- Creating Test Data ---")

user_id, wallet_id = create_customer("A")

with engine.begin() as connection:

    agent_user_id = connection.execute(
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
                'Wallet Test Agent',
                'AGENT'
            )
        """),
        {"phone": f"T-{test_id}-AG"}
    ).scalar_one()

    agent_id = connection.execute(
        text("""
            INSERT INTO dbo.agents (
                user_id,
                shop_name,
                commission_rate
            )
            OUTPUT INSERTED.id
            VALUES (
                :user_id,
                'Test Agent Shop',
                0.4000
            )
        """),
        {"user_id": agent_user_id}
    ).scalar_one()

    biller_id = connection.execute(
        text("""
            INSERT INTO dbo.billers (
                code,
                name,
                protocol,
                base_url
            )
            OUTPUT INSERTED.id
            VALUES (
                :code,
                'Wallet Test Biller',
                'REST_JSON',
                'http://test.invalid'
            )
        """),
        {"code": f"TEST-{test_id}"}
    ).scalar_one()

    service_id = connection.execute(
        text("""
            INSERT INTO dbo.biller_services (
                biller_id,
                code,
                name,
                min_amount,
                max_amount
            )
            OUTPUT INSERTED.id
            VALUES (
                :biller_id,
                'TEST_SERVICE',
                'Wallet Test Service',
                5,
                10000
            )
        """),
        {"biller_id": biller_id}
    ).scalar_one()

print("Customer ID:", user_id)
print("Wallet ID:", wallet_id)
print("Agent ID:", agent_id)
print("Biller ID:", biller_id)
print("Service ID:", service_id)

check_balance(user_id, "0.00", "0.00")

print("PASS: Test data creation")


# ==========================================
# 3. SUCCESSFUL AGENT CASH TOP-UP
# ==========================================

print("\n--- Testing Agent Cash Top-up ---")

result = top_up_wallet(
    user_id=user_id,
    amount=Decimal("1000.00"),
    method="AGENT_CASH",
    idempotency_key=f"AGENT-{test_id}",
    agent_id=agent_id
)

check_result(result, duplicate=False)
check_balance(user_id, "1000.00", "0.00")

print("PASS: Agent cash top-up")


# ==========================================
# 4. HOLD FUNDS
# ==========================================

print("\n--- Testing Hold Funds ---")

payment1 = create_payment(
    user_id,
    wallet_id,
    "300.00"
)

result = hold_funds(payment1)

check_result(result, duplicate=False)
check_balance(user_id, "700.00", "300.00")
check_hold_status(payment1, "ACTIVE")

print("PASS: Hold funds")


# ==========================================
# 5. DUPLICATE HOLD
# ==========================================

print("\n--- Testing Duplicate Hold ---")

result = hold_funds(payment1)

check_result(result, duplicate=True)
check_balance(user_id, "700.00", "300.00")

print("PASS: Duplicate hold prevention")


# ==========================================
# 6. RELEASE FUNDS
# ==========================================

print("\n--- Testing Release Funds ---")

result = release_funds(payment1)

check_result(result, duplicate=False)
check_balance(user_id, "1000.00", "0.00")
check_hold_status(payment1, "RELEASED")

print("PASS: Release funds")


# ==========================================
# 7. DUPLICATE RELEASE
# ==========================================

print("\n--- Testing Duplicate Release ---")

result = release_funds(payment1)

check_result(result, duplicate=True)
check_balance(user_id, "1000.00", "0.00")

print("PASS: Duplicate release prevention")


# ==========================================
# 8. CAPTURE RELEASED FUNDS
# ==========================================

print("\n--- Testing Capture After Release ---")

result = capture_held_funds(payment1)

check_result(result, success=False)
check_balance(user_id, "1000.00", "0.00")
check_hold_status(payment1, "RELEASED")

print("PASS: Released funds cannot be captured")


# ==========================================
# 9. CAPTURE HELD FUNDS
# ==========================================

print("\n--- Testing Capture Funds ---")

payment2 = create_payment(
    user_id,
    wallet_id,
    "400.00"
)

result = hold_funds(payment2)

check_result(result, duplicate=False)
check_balance(user_id, "600.00", "400.00")

result = capture_held_funds(payment2)

check_result(result, duplicate=False)
check_balance(user_id, "600.00", "0.00")
check_hold_status(payment2, "CAPTURED")

print("PASS: Capture held funds")


# ==========================================
# 10. DUPLICATE CAPTURE
# ==========================================

print("\n--- Testing Duplicate Capture ---")

result = capture_held_funds(payment2)

check_result(result, duplicate=True)
check_balance(user_id, "600.00", "0.00")

print("PASS: Duplicate capture prevention")


# ==========================================
# 11. RELEASE CAPTURED FUNDS
# ==========================================

print("\n--- Testing Release After Capture ---")

result = release_funds(payment2)

check_result(result, success=False)
check_balance(user_id, "600.00", "0.00")
check_hold_status(payment2, "CAPTURED")

print("PASS: Captured funds cannot be released")


# ==========================================
# 12. INSUFFICIENT FUNDS
# ==========================================

print("\n--- Testing Insufficient Funds ---")

payment3 = create_payment(
    user_id,
    wallet_id,
    "700.00"
)

result = hold_funds(payment3)

check_result(result, success=False)

assert "insufficient" in result["message"].lower()

check_balance(user_id, "600.00", "0.00")
check_hold_status(payment3, None)

print("PASS: Insufficient funds rejected")


# ==========================================
# 13. VERIFY LEDGER RECORDS
# ==========================================

print("\n--- Testing Ledger Integrity ---")

history = get_wallet_transactions(user_id)

assert history["success"] is True, history
assert history["count"] == 5

entry_types = [
    transaction["entry_type"]
    for transaction in history["transactions"]
]

assert entry_types.count("TOPUP") == 1
assert entry_types.count("HOLD") == 2
assert entry_types.count("RELEASE") == 1
assert entry_types.count("CHARGE") == 1

print("Ledger entries:", entry_types)

print("PASS: Ledger integrity")


# ==========================================
# 14. CONCURRENT PAYMENT REQUESTS
# ==========================================

print("\n--- Testing Concurrent Payments ---")

concurrent_user, concurrent_wallet = create_customer("B")

result = top_up_wallet(
    user_id=concurrent_user,
    amount=Decimal("1000.00"),
    method="CARD",
    idempotency_key=f"CONCURRENT-{test_id}"
)

check_result(result, duplicate=False)

concurrent_payment1 = create_payment(
    concurrent_user,
    concurrent_wallet,
    "700.00"
)

concurrent_payment2 = create_payment(
    concurrent_user,
    concurrent_wallet,
    "700.00"
)

barrier = Barrier(2)


def concurrent_hold(payment_id):
    barrier.wait(timeout=15)
    return hold_funds(payment_id)


with ThreadPoolExecutor(max_workers=2) as executor:

    future1 = executor.submit(
        concurrent_hold,
        concurrent_payment1
    )

    future2 = executor.submit(
        concurrent_hold,
        concurrent_payment2
    )

    result1 = future1.result()
    result2 = future2.result()

print("Concurrent payment 1:", result1)
print("Concurrent payment 2:", result2)

results = [result1, result2]

assert sum(
    result["success"] is True
    for result in results
) == 1

failed_result = next(
    result for result in results
    if result["success"] is False
)

assert "insufficient" in failed_result["message"].lower()

check_balance(concurrent_user, "300.00", "700.00")

with engine.connect() as connection:

    active_holds = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM dbo.payment_holds
            WHERE wallet_id = :wallet_id
              AND status = 'ACTIVE'
        """),
        {"wallet_id": concurrent_wallet}
    ).scalar_one()

assert active_holds == 1

print("PASS: Concurrent payments prevented overspending")


# ==========================================
# 15. CONCURRENT DUPLICATE TOP-UPS
# ==========================================

print("\n--- Testing Concurrent Duplicate Top-ups ---")

duplicate_user, duplicate_wallet = create_customer("C")

duplicate_key = f"DUPLICATE-{test_id}"

topup_barrier = Barrier(2)


def concurrent_topup():
    topup_barrier.wait(timeout=15)

    return top_up_wallet(
        user_id=duplicate_user,
        amount=Decimal("500.00"),
        method="CARD",
        idempotency_key=duplicate_key
    )


with ThreadPoolExecutor(max_workers=2) as executor:

    future1 = executor.submit(concurrent_topup)
    future2 = executor.submit(concurrent_topup)

    result1 = future1.result()
    result2 = future2.result()

print("Concurrent top-up 1:", result1)
print("Concurrent top-up 2:", result2)

assert result1["success"] is True, result1
assert result2["success"] is True, result2

assert sorted([
    result1["duplicate"],
    result2["duplicate"]
]) == [False, True]

check_balance(duplicate_user, "500.00", "0.00")

with engine.connect() as connection:

    topup_count = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM dbo.wallet_topups
            WHERE wallet_id = :wallet_id
        """),
        {"wallet_id": duplicate_wallet}
    ).scalar_one()

    ledger_count = connection.execute(
        text("""
            SELECT COUNT(*)
            FROM dbo.ledger_entries
            WHERE wallet_id = :wallet_id
              AND entry_type = 'TOPUP'
        """),
        {"wallet_id": duplicate_wallet}
    ).scalar_one()

assert topup_count == 1
assert ledger_count == 1

print("PASS: Concurrent duplicate top-up prevention")


# ==========================================
# FINAL RESULT
# ==========================================

print("\n" + "=" * 50)
print("ALL WALLET PAYMENT TESTS PASSED!")
print("=" * 50)
