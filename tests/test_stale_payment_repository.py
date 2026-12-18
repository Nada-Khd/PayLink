from unittest.mock import MagicMock

import pytest

from app.payments import stale_payment_repository as repository


@pytest.fixture
def database(monkeypatch):

    engine = MagicMock()
    connection = MagicMock()

    engine.connect.return_value.__enter__.return_value = (
        connection
    )

    monkeypatch.setattr(
        repository,
        "engine",
        engine
    )

    return connection


def test_get_stale_payments(database):

    database.execute.return_value.mappings.return_value.all.return_value = [
        {
            "payment_id": 123,
            "state": "SENT_TO_BILLER",
            "biller_code": "TOPUPNET"
        },
        {
            "payment_id": 124,
            "state": "SENT_TO_BILLER",
            "biller_code": "ELECTROCO"
        }
    ]

    result = repository.get_stale_sent_payments()

    assert len(result) == 2
    assert result[0]["payment_id"] == 123
    assert result[1]["payment_id"] == 124

    parameters = database.execute.call_args.args[1]

    assert parameters == {
        "wait_seconds": 60,
        "limit": 50
    }


def test_no_stale_payments(database):

    database.execute.return_value.mappings.return_value.all.return_value = []

    assert repository.get_stale_sent_payments() == []


def test_custom_parameters(database):

    database.execute.return_value.mappings.return_value.all.return_value = []

    repository.get_stale_sent_payments(
        wait_seconds=120,
        limit=20
    )

    parameters = database.execute.call_args.args[1]

    assert parameters == {
        "wait_seconds": 120,
        "limit": 20
    }


@pytest.mark.parametrize(
    "wait_seconds",
    [0, -1, 29, 86401, True, None, "60", 60.5]
)
def test_invalid_wait(database, wait_seconds):

    with pytest.raises(ValueError, match="Wait time"):

        repository.get_stale_sent_payments(
            wait_seconds=wait_seconds
        )

    database.execute.assert_not_called()


@pytest.mark.parametrize(
    "limit",
    [0, -1, 201, True, None, "50", 1.5]
)
def test_invalid_limit(database, limit):

    with pytest.raises(ValueError, match="Limit"):

        repository.get_stale_sent_payments(
            limit=limit
        )

    database.execute.assert_not_called()


def test_payment_is_stale(database):

    database.execute.return_value.first.return_value = (
        123,
    )

    assert repository.is_sent_payment_stale(123)


def test_payment_is_not_stale(database):

    database.execute.return_value.first.return_value = None

    assert not repository.is_sent_payment_stale(123)


def test_stale_check_parameters(database):

    repository.is_sent_payment_stale(
        123,
        wait_seconds=120
    )

    parameters = database.execute.call_args.args[1]

    assert parameters == {
        "payment_id": 123,
        "wait_seconds": 120
    }


def test_stale_check_invalid_wait(database):

    with pytest.raises(ValueError, match="Wait time"):

        repository.is_sent_payment_stale(
            123,
            wait_seconds=0
        )

    database.execute.assert_not_called()