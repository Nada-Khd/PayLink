from decimal import Decimal
from unittest.mock import MagicMock

from app import wallet


def make_result(first=None, rowcount=1):
    result = MagicMock()
    result.mappings.return_value.first.return_value = first
    result.rowcount = rowcount
    return result


def setup_release(monkeypatch, hold_status="ACTIVE",
                  hold_exists=True, wallet_exists=True,
                  update_rowcount=1):

    connection = MagicMock()
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = connection

    monkeypatch.setattr(wallet, "engine", engine)

    hold = {
        "id": 10,
        "wallet_id": 1,
        "amount": Decimal("102.50"),
        "status": hold_status,
    }

    locked_hold = {
        "id": 10,
        "amount": Decimal("102.50"),
        "status": hold_status,
    }

    def execute(query, params=None):
        sql = str(query)

        if "FROM dbo.payment_holds WITH (UPDLOCK, HOLDLOCK)" in sql:
            return make_result(first=locked_hold)

        if "FROM dbo.payment_holds" in sql:
            return make_result(first=hold if hold_exists else None)

        if "UPDATE dbo.payment_holds" in sql:
            return make_result(rowcount=update_rowcount)

        return make_result()

    connection.execute.side_effect = execute

    monkeypatch.setattr(
        wallet,
        "_lock_wallet",
        lambda connection, wallet_id: wallet_exists
    )

    ledger_mock = MagicMock()
    monkeypatch.setattr(wallet, "_insert_ledger_entry", ledger_mock)

    return connection, ledger_mock


def test_release_funds_success(monkeypatch):
    connection, ledger_mock = setup_release(monkeypatch)

    result = wallet.release_funds(50)

    assert result["success"] is True
    assert result["duplicate"] is False
    assert result["amount"] == Decimal("102.50")

    ledger_mock.assert_called_once_with(
        connection,
        1,
        "RELEASE",
        Decimal("102.50"),
        Decimal("-102.50"),
        "Held funds released after payment failure",
        50,
    )


def test_release_funds_duplicate(monkeypatch):
    _connection, ledger_mock = setup_release(
        monkeypatch,
        hold_status="RELEASED",
    )

    result = wallet.release_funds(50)

    assert result["success"] is True
    assert result["duplicate"] is True
    ledger_mock.assert_not_called()


def test_release_funds_rejects_missing_hold(monkeypatch):
    _connection, ledger_mock = setup_release(
        monkeypatch,
        hold_exists=False,
    )

    result = wallet.release_funds(50)

    assert result["success"] is False
    assert result["message"] == "Hold not found."
    ledger_mock.assert_not_called()


def test_release_funds_rejects_missing_wallet(monkeypatch):
    _connection, ledger_mock = setup_release(
        monkeypatch,
        wallet_exists=False,
    )

    result = wallet.release_funds(50)

    assert result["success"] is False
    assert result["message"] == "Wallet not found."
    ledger_mock.assert_not_called()


def test_release_funds_rejects_non_active_hold(monkeypatch):
    _connection, ledger_mock = setup_release(
        monkeypatch,
        hold_status="CAPTURED",
    )

    result = wallet.release_funds(50)

    assert result["success"] is False
    assert "Only active holds" in result["message"]
    ledger_mock.assert_not_called()


def test_release_funds_rejects_failed_update(monkeypatch):
    _connection, ledger_mock = setup_release(
        monkeypatch,
        update_rowcount=0,
    )

    result = wallet.release_funds(50)

    assert result["success"] is False
    assert result["message"] == "Could not release the hold."
    ledger_mock.assert_not_called()
