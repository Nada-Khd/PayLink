
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from sqlalchemy import text

from app.database import engine

CENT = Decimal("0.01")


def _convert_amount(amount):
    """Convert an amount to Decimal and require two decimal places."""
    try:
        value = Decimal(str(amount))

        if not value.is_finite():
            raise ValueError("Amount must be a valid number.")

        if value <= 0:
            raise ValueError("Amount must be greater than zero.")

        if value != value.quantize(CENT):
            raise ValueError("Amount cannot have more than two decimal places.")

        return value

    except (InvalidOperation, ValueError) as error:
        raise ValueError(str(error))


def _get_balance(connection, wallet_id):
    """Calculate wallet balances from ledger entries."""

    query = text("""
        SELECT
            COALESCE(SUM(available_delta), 0) AS available_balance,
            COALESCE(SUM(held_delta), 0) AS held_balance
        FROM dbo.ledger_entries
        WHERE wallet_id = :wallet_id
    """)

    result = connection.execute(
        query,
        {"wallet_id": wallet_id}
    ).mappings().first()

    return result


def _lock_wallet(connection, wallet_id):
    """Lock a wallet row while a balance-changing operation runs."""

    query = text("""
        SELECT id
        FROM dbo.wallets WITH (UPDLOCK, HOLDLOCK)
        WHERE id = :wallet_id
    """)

    return connection.execute(
        query,
        {"wallet_id": wallet_id}
    ).first()


def _insert_ledger_entry(
    connection,
    wallet_id,
    entry_type,
    available_delta,
    held_delta,
    description,
    payment_id=None
):
    """Insert one wallet ledger entry."""

    query = text("""
        INSERT INTO dbo.ledger_entries (
            wallet_id,
            payment_id,
            entry_type,
            available_delta,
            held_delta,
            description,
            created_at
        )
        VALUES (
            :wallet_id,
            :payment_id,
            :entry_type,
            :available_delta,
            :held_delta,
            :description,
            SYSUTCDATETIME()
        )
    """)

    connection.execute(
        query,
        {
            "wallet_id": wallet_id,
            "payment_id": payment_id,
            "entry_type": entry_type,
            "available_delta": available_delta,
            "held_delta": held_delta,
            "description": description
        }
    )



def get_wallet_balance(user_id):

    query = text("""
        SELECT
            w.id AS wallet_id,
            w.account_code,
            w.currency,
            COALESCE(SUM(le.available_delta), 0)
                AS available_balance,
            COALESCE(SUM(le.held_delta), 0)
                AS held_balance

        FROM dbo.wallets w

        LEFT JOIN dbo.ledger_entries le
            ON w.id = le.wallet_id

        WHERE w.owner_user_id = :user_id
          AND w.wallet_type = 'CUSTOMER'

        GROUP BY
            w.id,
            w.account_code,
            w.currency
    """)

    try:
        with engine.connect() as connection:
            wallet = connection.execute(
                query,
                {"user_id": user_id}
            ).mappings().first()

        if wallet is None:
            return {
                "success": False,
                "message": "Wallet not found."
            }

        return {
            "success": True,
            "wallet_id": wallet["wallet_id"],
            "account_code": wallet["account_code"],
            "currency": wallet["currency"],
            "available_balance": wallet["available_balance"],
            "held_balance": wallet["held_balance"]
        }

    except Exception as error:  # noqa: BLE001
        return {
            "success": False,
            "message": str(error)
        }



def top_up_wallet(
    user_id,
    amount,
    method,
    idempotency_key,
    agent_id=None
):
    """
    Add money using a simulated card or agent cash.

    The same wallet and idempotency key cannot be credited twice.
    """

    try:
        amount = _convert_amount(amount)
        method = method.upper()

        if method not in ("CARD", "AGENT_CASH"):
            return {
                "success": False,
                "message": "Method must be CARD or AGENT_CASH."
            }

        if not idempotency_key or not idempotency_key.strip():
            return {
                "success": False,
                "message": "An idempotency key is required."
            }

        if len(idempotency_key) > 150:
            return {
                "success": False,
                "message": "Idempotency key is too long."
            }

        if method == "AGENT_CASH" and agent_id is None:
            return {
                "success": False,
                "message": "Agent ID is required for agent cash top-ups."
            }

        with engine.begin() as connection:


            wallet_query = text("""
                SELECT id
                FROM dbo.wallets
                WHERE owner_user_id = :user_id
                  AND wallet_type = 'CUSTOMER'
            """)

            wallet = connection.execute(
                wallet_query,
                {"user_id": user_id}
            ).first()

            if wallet is None:
                return {
                    "success": False,
                    "message": "Wallet not found."
                }

            wallet_id = wallet.id


            if not _lock_wallet(connection, wallet_id):
                return {
                    "success": False,
                    "message": "Wallet not found."
                }


            duplicate_query = text("""
                SELECT id, amount, method, reference
                FROM dbo.wallet_topups WITH (UPDLOCK, HOLDLOCK)
                WHERE wallet_id = :wallet_id
                  AND idempotency_key = :idempotency_key
            """)

            duplicate = connection.execute(
                duplicate_query,
                {
                    "wallet_id": wallet_id,
                    "idempotency_key": idempotency_key
                }
            ).mappings().first()

            if duplicate is not None:

                if (
                    duplicate["amount"] == amount
                    and duplicate["method"] == method
                ):
                    return {
                        "success": True,
                        "duplicate": True,
                        "message": "This top-up was already processed.",
                        "reference": duplicate["reference"]
                    }

                return {
                    "success": False,
                    "message": "This idempotency key was already used with different details."
                }

            if method == "AGENT_CASH":
                agent = connection.execute(
                    text("""
                        SELECT a.id
                        FROM dbo.agents AS a
                        INNER JOIN dbo.users AS u
                            ON u.id = a.user_id
                        WHERE a.id = :agent_id
                          AND u.role = 'AGENT'
                          AND u.status = 'ACTIVE'
                    """),
                    {"agent_id": agent_id}
                ).first()

                if agent is None:
                    return {
                        "success": False,
                        "message": "Agent not found or inactive."
                    }

            reference = "TOPUP-" + uuid4().hex.upper()


            insert_topup = text("""
                INSERT INTO dbo.wallet_topups (
                    wallet_id,
                    amount,
                    method,
                    reference,
                    idempotency_key,
                    agent_id,
                    status,
                    created_at
                )
                VALUES (
                    :wallet_id,
                    :amount,
                    :method,
                    :reference,
                    :idempotency_key,
                    :agent_id,
                    'COMPLETED',
                    SYSUTCDATETIME()
                )
            """)

            connection.execute(
                insert_topup,
                {
                    "wallet_id": wallet_id,
                    "amount": amount,
                    "method": method,
                    "reference": reference,
                    "idempotency_key": idempotency_key,
                    "agent_id": agent_id
                }
            )


            _insert_ledger_entry(
                connection,
                wallet_id,
                "TOPUP",
                amount,
                Decimal("0.00"),
                f"Wallet top-up using {method}"
            )

        return {
            "success": True,
            "duplicate": False,
            "message": "Wallet topped up successfully.",
            "reference": reference,
            "amount": amount
        }

    except Exception as error:  # noqa: BLE001
        return {
            "success": False,
            "message": str(error)
        }



def hold_funds(payment_id):

    try:
        with engine.begin() as connection:


            payment_query = text("""
                SELECT id, wallet_id, total
                FROM dbo.payments WITH (UPDLOCK, HOLDLOCK)
                WHERE id = :payment_id
            """)

            payment = connection.execute(
                payment_query,
                {"payment_id": payment_id}
            ).mappings().first()

            if payment is None:
                return {
                    "success": False,
                    "message": "Payment not found."
                }

            wallet_id = payment["wallet_id"]

            if wallet_id is None or payment["total"] is None:
                return {
                    "success": False,
                    "message": "Payment does not have a wallet or total amount."
                }

            amount = _convert_amount(payment["total"])

            if not _lock_wallet(connection, wallet_id):
                return {
                    "success": False,
                    "message": "Wallet not found."
                }

            existing_query = text("""
                SELECT id, status, amount
                FROM dbo.payment_holds WITH (UPDLOCK, HOLDLOCK)
                WHERE payment_id = :payment_id
            """)

            existing = connection.execute(
                existing_query,
                {"payment_id": payment_id}
            ).mappings().first()

            if existing is not None:

                if (
                    existing["status"] == "ACTIVE"
                    and existing["amount"] == amount
                ):
                    return {
                        "success": True,
                        "duplicate": True,
                        "message": "Funds are already held for this payment.",
                        "hold_id": existing["id"]
                    }

                return {
                    "success": False,
                    "message": "This payment already has a non-active or different hold."
                }

            balance = _get_balance(connection, wallet_id)

            if balance["available_balance"] < amount:
                return {
                    "success": False,
                    "message": "Insufficient available balance."
                }

            hold_query = text("""
                INSERT INTO dbo.payment_holds (
                    payment_id,
                    wallet_id,
                    amount,
                    status,
                    created_at
                )
                OUTPUT INSERTED.id
                VALUES (
                    :payment_id,
                    :wallet_id,
                    :amount,
                    'ACTIVE',
                    SYSUTCDATETIME()
                )
            """)

            hold_id = connection.execute(
                hold_query,
                {
                    "payment_id": payment_id,
                    "wallet_id": wallet_id,
                    "amount": amount
                }
            ).scalar_one()

            _insert_ledger_entry(
                connection,
                wallet_id,
                "HOLD",
                -amount,
                amount,
                "Funds held for payment",
                payment_id
            )

        return {
            "success": True,
            "duplicate": False,
            "message": "Funds held successfully.",
            "hold_id": hold_id,
            "amount": amount
        }

    except Exception as error:  # noqa: BLE001
        return {
            "success": False,
            "message": str(error)
        }


def release_funds(payment_id):

    try:
        with engine.begin() as connection:

            # Find the hold.
            hold_query = text("""
                SELECT id, wallet_id, amount, status
                FROM dbo.payment_holds
                WHERE payment_id = :payment_id
            """)

            hold = connection.execute(
                hold_query,
                {"payment_id": payment_id}
            ).mappings().first()

            if hold is None:
                return {
                    "success": False,
                    "message": "Hold not found."
                }

            wallet_id = hold["wallet_id"]

            if not _lock_wallet(connection, wallet_id):
                return {
                    "success": False,
                    "message": "Wallet not found."
                }

            locked_hold_query = text("""
                SELECT id, amount, status
                FROM dbo.payment_holds WITH (UPDLOCK, HOLDLOCK)
                WHERE id = :hold_id
            """)

            locked_hold = connection.execute(
                locked_hold_query,
                {"hold_id": hold["id"]}
            ).mappings().first()

            if locked_hold["status"] == "RELEASED":
                return {
                    "success": True,
                    "duplicate": True,
                    "message": "Funds were already released."
                }

            if locked_hold["status"] != "ACTIVE":
                return {
                    "success": False,
                    "message": "Only active holds can be released."
                }

            amount = locked_hold["amount"]

            update_query = text("""
                UPDATE dbo.payment_holds
                SET status = 'RELEASED',
                    released_at = SYSUTCDATETIME()
                WHERE id = :hold_id
                  AND status = 'ACTIVE'
            """)

            result = connection.execute(
                update_query,
                {"hold_id": hold["id"]}
            )

            if result.rowcount != 1:
                raise RuntimeError("Could not release the hold.")

            _insert_ledger_entry(
                connection,
                wallet_id,
                "RELEASE",
                amount,
                -amount,
                "Held funds released after payment failure",
                payment_id
            )

        return {
            "success": True,
            "duplicate": False,
            "message": "Held funds released successfully.",
            "amount": amount
        }

    except Exception as error:  # noqa: BLE001
        return {
            "success": False,
            "message": str(error)
        }



def capture_held_funds(payment_id):
    """Capture customer funds and distribute settlement credits atomically."""

    try:
        with engine.begin() as connection:

            hold = connection.execute(text("""
                SELECT id, wallet_id, amount, status
                FROM dbo.payment_holds
                WHERE payment_id = :payment_id
            """), {"payment_id": payment_id}).mappings().first()

            if hold is None:
                return {"success": False, "message": "Hold not found."}

            payment = connection.execute(text("""
                SELECT id, wallet_id, amount, fee, total,
                       commission, agent_id
                FROM dbo.payments WITH (UPDLOCK, HOLDLOCK)
                WHERE id = :payment_id
            """), {"payment_id": payment_id}).mappings().first()

            if payment is None:
                return {"success": False, "message": "Payment not found."}

            if payment["wallet_id"] != hold["wallet_id"]:
                raise ValueError("Payment and hold wallet do not match.")

            amount = Decimal(str(payment["amount"]))
            fee = Decimal(str(payment["fee"]))
            total = Decimal(str(payment["total"]))
            commission = Decimal(str(payment["commission"]))

            values = (amount, fee, total, commission)

            if any(not value.is_finite() for value in values):
                raise ValueError("Payment amounts must be finite.")

            if (
                amount <= 0
                or fee < 0
                or commission < 0
                or commission > fee
                or total != amount + fee
                or total != Decimal(str(hold["amount"]))
            ):
                raise ValueError("Payment settlement amounts are invalid.")

            paylink_income = fee - commission

            system_wallets = connection.execute(text("""
                SELECT id, wallet_type
                FROM dbo.wallets
                WHERE owner_user_id IS NULL
                  AND wallet_type IN (
                      'PAYLINK_REVENUE', 'BILLER_PAYABLE'
                  )
            """)).mappings().all()

            wallet_by_type = {
                row["wallet_type"]: row["id"]
                for row in system_wallets
            }

            if (
                len(system_wallets) != 2
                or "PAYLINK_REVENUE" not in wallet_by_type
                or "BILLER_PAYABLE" not in wallet_by_type
            ):
                raise RuntimeError("System settlement wallets are missing or duplicated.")

            agent_wallet_id = None

            if commission > 0:
                if payment["agent_id"] is None:
                    raise ValueError(
                        "Commission exists but payment has no agent."
                    )

                agent_wallet = connection.execute(text("""
                    SELECT w.id
                    FROM dbo.agents AS a
                    INNER JOIN dbo.wallets AS w
                        ON w.owner_user_id = a.user_id
                       AND w.wallet_type = 'AGENT'
                    WHERE a.id = :agent_id
                """), {"agent_id": payment["agent_id"]}).scalar_one_or_none()

                if agent_wallet is None:
                    raise RuntimeError(
                        "Agent wallet is missing; settlement cannot proceed."
                    )

                agent_wallet_id = agent_wallet

            wallet_ids = {
                hold["wallet_id"],
                wallet_by_type["PAYLINK_REVENUE"],
                wallet_by_type["BILLER_PAYABLE"]
            }

            if agent_wallet_id is not None:
                wallet_ids.add(agent_wallet_id)

            for wallet_id in sorted(wallet_ids):
                if not _lock_wallet(connection, wallet_id):
                    raise RuntimeError(
                        f"Settlement wallet {wallet_id} was not found."
                    )

            locked_hold = connection.execute(text("""
                SELECT id, amount, status
                FROM dbo.payment_holds WITH (UPDLOCK, HOLDLOCK)
                WHERE id = :hold_id
            """), {"hold_id": hold["id"]}).mappings().first()

            if locked_hold is None:
                raise RuntimeError("Payment hold was not found.")

            expected_entries = {
                "CHARGE": (
                    hold["wallet_id"], Decimal("0.00"), -total
                ),
                "BILLER_PAYABLE": (
                    wallet_by_type["BILLER_PAYABLE"],
                    amount, Decimal("0.00")
                ),
                "FEE_INCOME": (
                    wallet_by_type["PAYLINK_REVENUE"],
                    paylink_income, Decimal("0.00")
                )
            }

            if commission > 0:
                expected_entries["COMMISSION"] = (
                    agent_wallet_id, commission, Decimal("0.00")
                )

            if locked_hold["status"] == "CAPTURED":
                recorded = connection.execute(text("""
                    SELECT entry_type, wallet_id,
                           available_delta, held_delta
                    FROM dbo.ledger_entries
                    WHERE payment_id = :payment_id
                      AND entry_type IN (
                          'CHARGE', 'BILLER_PAYABLE',
                          'COMMISSION', 'FEE_INCOME'
                      )
                """), {"payment_id": payment_id}).mappings().all()

                actual_entries = {
                    row["entry_type"]: (
                        row["wallet_id"],
                        Decimal(str(row["available_delta"])),
                        Decimal(str(row["held_delta"]))
                    )
                    for row in recorded
                }

                if actual_entries != expected_entries:
                    raise RuntimeError(
                        "Hold is captured but settlement entries are "
                        "missing or inconsistent. Manual recovery is required."
                    )

                return {
                    "success": True,
                    "duplicate": True,
                    "message": "Funds and settlement were already captured."
                }

            if locked_hold["status"] != "ACTIVE":
                return {
                    "success": False,
                    "message": "Only active holds can be captured."
                }

            result = connection.execute(text("""
                UPDATE dbo.payment_holds
                SET status = 'CAPTURED'
                WHERE id = :hold_id AND status = 'ACTIVE'
            """), {"hold_id": hold["id"]})

            if result.rowcount != 1:
                raise RuntimeError("Could not capture the hold.")

            _insert_ledger_entry(
                connection,
                hold["wallet_id"],
                "CHARGE",
                Decimal("0.00"),
                -total,
                "Held funds captured after successful payment",
                payment_id
            )

            _insert_ledger_entry(
                connection,
                wallet_by_type["BILLER_PAYABLE"],
                "BILLER_PAYABLE",
                amount,
                Decimal("0.00"),
                "Payment amount payable to biller",
                payment_id
            )

            if commission > 0:
                _insert_ledger_entry(
                    connection,
                    agent_wallet_id,
                    "COMMISSION",
                    commission,
                    Decimal("0.00"),
                    "Agent commission for completed payment",
                    payment_id
                )

            _insert_ledger_entry(
                connection,
                wallet_by_type["PAYLINK_REVENUE"],
                "FEE_INCOME",
                paylink_income,
                Decimal("0.00"),
                "PayLink income after agent commission",
                payment_id
            )

        return {
            "success": True,
            "duplicate": False,
            "message": "Funds captured and settlement recorded.",
            "amount": total
        }

    except Exception as error:  # noqa: BLE001
        return {"success": False, "message": str(error)}


def get_wallet_transactions(user_id, limit=50):

    try:
        if not isinstance(limit, int) or isinstance(limit, bool):
            return {
                "success": False,
                "message": "Limit must be an integer."
            }

        if limit < 1 or limit > 200:
            return {
                "success": False,
                "message": "Limit must be between 1 and 200."
            }

        query = text("""
            SELECT TOP (:limit)
                le.id,
                le.payment_id,
                le.entry_type,
                le.available_delta,
                le.held_delta,
                le.description,
                le.created_at

            FROM dbo.ledger_entries le

            INNER JOIN dbo.wallets w
                ON le.wallet_id = w.id

            WHERE w.owner_user_id = :user_id
              AND w.wallet_type = 'CUSTOMER'

            ORDER BY le.created_at DESC, le.id DESC
        """)

        with engine.connect() as connection:
            rows = connection.execute(
                query,
                {
                    "user_id": user_id,
                    "limit": limit
                }
            ).mappings().all()

        transactions = [
            dict(row)
            for row in rows
        ]

        return {
            "success": True,
            "count": len(transactions),
            "transactions": transactions
        }

    except Exception as error:  # noqa: BLE001
        return {
            "success": False,
            "message": str(error)
        }


if __name__ == "__main__":

    print("\n===== PayLink Wallet Module =====")
    print("1. Get wallet balance")
    print("2. Get transaction history")

    choice = input("\nChoose an option: ").strip()
    customer_id = int(input("Enter Customer ID: "))

    if choice == "1":

        result = get_wallet_balance(customer_id)

        if result["success"]:
            print("\nWallet found!")
            print("Wallet ID:", result["wallet_id"])
            print("Account Code:", result["account_code"])
            print("Currency:", result["currency"])
            print("Available Balance:", result["available_balance"])
            print("Held Balance:", result["held_balance"])
        else:
            print("\nError:", result["message"])

    elif choice == "2":

        result = get_wallet_transactions(customer_id)

        if result["success"]:
            print("\nTransaction History:")

            for transaction in result["transactions"]:
                print("------------------------------")
                print("Entry ID:", transaction["id"])
                print("Type:", transaction["entry_type"])
                print("Available change:", transaction["available_delta"])
                print("Held change:", transaction["held_delta"])
                print("Description:", transaction["description"])
                print("Date:", transaction["created_at"])

        else:
            print("\nError:", result["message"])

    else:
        print("Invalid option.")
