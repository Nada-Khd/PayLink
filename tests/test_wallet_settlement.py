from decimal import Decimal
from unittest.mock import MagicMock

from app import wallet


def make_result(first=None, all_rows=None, scalar=None, rowcount=1):
    result = MagicMock()
    result.first.return_value = first
    result.mappings.return_value.first.return_value = first
    result.mappings.return_value.all.return_value = all_rows or []
    result.scalar_one_or_none.return_value = scalar
    result.rowcount = rowcount
    return result


def setup_capture(monkeypatch, hold_status="ACTIVE",
                  commission=Decimal("1.00"),
                  agent_wallet=4,
                  hold_exists=True,
                  payment_exists=True,
                  amount=Decimal("100.00"),
                  fee=Decimal("2.50"),
                  total=Decimal("102.50")):

    connection = MagicMock()
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = connection
    monkeypatch.setattr(wallet, "engine", engine)

    hold = {
        "id": 10,
        "wallet_id": 1,
        "amount": total,
        "status": hold_status
    }

    payment = {
        "id": 50,
        "wallet_id": 1,
        "amount": amount,
        "fee": fee,
        "total": total,
        "commission": commission,
        "agent_id": 7 if commission > 0 else None
    }

    recorded = [
        {
            "entry_type": "CHARGE",
            "wallet_id": 1,
            "available_delta": Decimal("0.00"),
            "held_delta": Decimal("-102.50")
        },
        {
            "entry_type": "BILLER_PAYABLE",
            "wallet_id": 3,
            "available_delta": Decimal("100.00"),
            "held_delta": Decimal("0.00")
        },
        {
            "entry_type": "COMMISSION",
            "wallet_id": 4,
            "available_delta": Decimal("1.00"),
            "held_delta": Decimal("0.00")
        },
        {
            "entry_type": "FEE_INCOME",
            "wallet_id": 2,
            "available_delta": Decimal("1.50"),
            "held_delta": Decimal("0.00")
        }
    ]

    def execute(query, params=None):
        sql = str(query)

        if "FROM dbo.payment_holds" in sql and "UPDLOCK" not in sql:
            return make_result(first=hold if hold_exists else None)

        if "FROM dbo.payments" in sql:
            return make_result(first=payment if payment_exists else None)

        if "SELECT id, wallet_type" in sql:
            return make_result(all_rows=[
                {"id": 2, "wallet_type": "PAYLINK_REVENUE"},
                {"id": 3, "wallet_type": "BILLER_PAYABLE"}
            ])

        if "FROM dbo.agents AS a" in sql:
            return make_result(scalar=agent_wallet)

        if "FROM dbo.wallets WITH (UPDLOCK, HOLDLOCK)" in sql:
            return make_result(first=(1,))

        if "FROM dbo.payment_holds WITH (UPDLOCK, HOLDLOCK)" in sql:
            return make_result(first={
                "id": 10,
                "amount": total,
                "status": hold_status
            })

        if "FROM dbo.ledger_entries" in sql:
            return make_result(all_rows=recorded)

        if "UPDATE dbo.payment_holds" in sql:
            return make_result(rowcount=1)

        return make_result()

    connection.execute.side_effect = execute

    return connection


def test_capture_held_funds_success(monkeypatch):
    connection = setup_capture(monkeypatch)

    result = wallet.capture_held_funds(50)

    assert result["success"] is True
    assert result["duplicate"] is False
    assert result["amount"] == Decimal("102.50")

    inserted = [
        call for call in connection.execute.call_args_list
        if "INSERT INTO dbo.ledger_entries" in str(call[0][0])
    ]

    assert len(inserted) == 4

    entries = [call[0][1] for call in inserted]

    assert {entry["entry_type"] for entry in entries} == {
        "CHARGE", "BILLER_PAYABLE", "COMMISSION", "FEE_INCOME"
    }


def test_capture_held_funds_duplicate(monkeypatch):
    connection = setup_capture(monkeypatch, hold_status="CAPTURED")

    result = wallet.capture_held_funds(50)

    assert result["success"] is True
    assert result["duplicate"] is True

    inserted = [
        call for call in connection.execute.call_args_list
        if "INSERT INTO dbo.ledger_entries" in str(call[0][0])
    ]

    assert inserted == []


def test_capture_rejects_missing_hold(monkeypatch):
    setup_capture(monkeypatch, hold_exists=False)

    result = wallet.capture_held_funds(50)

    assert result["success"] is False
    assert result["message"] == "Hold not found."


def test_capture_rejects_missing_payment(monkeypatch):
    setup_capture(monkeypatch, payment_exists=False)

    result = wallet.capture_held_funds(50)

    assert result["success"] is False
    assert result["message"] == "Payment not found."


def test_capture_rejects_invalid_total(monkeypatch):
    setup_capture(
        monkeypatch,
        total=Decimal("105.00")
    )

    result = wallet.capture_held_funds(50)

    assert result["success"] is False
    assert "invalid" in result["message"].lower()


def test_capture_rejects_missing_agent_wallet(monkeypatch):
    setup_capture(monkeypatch, agent_wallet=None)

    result = wallet.capture_held_funds(50)

    assert result["success"] is False
    assert "Agent wallet is missing" in result["message"]


def test_capture_rejects_missing_system_wallets(monkeypatch):
    connection = setup_capture(monkeypatch)

    original_execute = connection.execute.side_effect

    def execute_without_system_wallets(query, params=None):
        if "SELECT id, wallet_type" in str(query):
            return make_result(all_rows=[
                {"id": 2, "wallet_type": "PAYLINK_REVENUE"}
            ])
        return original_execute(query, params)

    connection.execute.side_effect = execute_without_system_wallets

    result = wallet.capture_held_funds(50)

    assert result["success"] is False
    assert "System settlement wallets" in result["message"]


def test_capture_rejects_commission_without_agent(monkeypatch):
    connection = setup_capture(monkeypatch)

    original_execute = connection.execute.side_effect

    def execute_without_agent(query, params=None):
        if "FROM dbo.payments" in str(query):
            payment = {
                "id": 50,
                "wallet_id": 1,
                "amount": Decimal("100.00"),
                "fee": Decimal("2.50"),
                "total": Decimal("102.50"),
                "commission": Decimal("1.00"),
                "agent_id": None
            }
            return make_result(first=payment)
        return original_execute(query, params)

    connection.execute.side_effect = execute_without_agent

    result = wallet.capture_held_funds(50)

    assert result["success"] is False
    assert "no agent" in result["message"].lower()
