from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from app.payments import resolution_repository as repository


@pytest.fixture
def database(monkeypatch):

    engine = MagicMock()
    connection = MagicMock()

    engine.begin.return_value.__enter__.return_value = (
        connection
    )

    engine.connect.return_value.__enter__.return_value = (
        connection
    )

    monkeypatch.setattr(repository, "engine", engine)

    return connection


@pytest.fixture
def confirmed_at():
    return datetime.now(UTC)


def test_get_confirmed_result(database, confirmed_at):

    database.execute.return_value.mappings.return_value.first.return_value = {
        "payment_id": 123,
        "confirmed_biller_result": "SUCCESS",
        "biller_result_confirmed_at": confirmed_at,
        "biller_result_source": "STATUS_QUERY"
    }

    result = repository.get_confirmed_result(123)

    assert result["confirmed_biller_result"] == "SUCCESS"
    assert result["payment_id"] == 123


def test_get_unconfirmed_result(database):

    database.execute.return_value.mappings.return_value.first.return_value = {
        "payment_id": 123,
        "confirmed_biller_result": None
    }

    assert repository.get_confirmed_result(123) is None


def test_get_missing_payment(database):

    database.execute.return_value.mappings.return_value.first.return_value = None

    with pytest.raises(ValueError, match="Payment not found"):
        repository.get_confirmed_result(123)


@pytest.mark.parametrize(
    "result",
    ["SUCCESS", "FAILED"]
)
@pytest.mark.parametrize(
    "source",
    ["PAYMENT_RESPONSE", "CALLBACK", "STATUS_QUERY", "SETTLEMENT"]
)
def test_record_new_result(
    database,
    confirmed_at,
    result,
    source
):

    selected = MagicMock()
    updated = MagicMock()

    selected.mappings.return_value.first.return_value = {
        "id": 123,
        "state": "UNKNOWN",
        "confirmed_biller_result": None
    }

    updated.mappings.return_value.one.return_value = {
        "confirmed_biller_result": result,
        "biller_result_confirmed_at": confirmed_at,
        "biller_result_source": source
    }

    database.execute.side_effect = [
        selected,
        updated
    ]

    stored = repository.record_confirmed_result(
        123,
        result,
        source
    )

    assert stored["success"]
    assert not stored["duplicate"]
    assert stored["result"] == result
    assert stored["source"] == source
    assert stored["confirmed_at"] == confirmed_at

    assert database.execute.call_count == 2


def test_duplicate_result(database, confirmed_at):

    database.execute.return_value.mappings.return_value.first.return_value = {
        "id": 123,
        "state": "COMPLETED",
        "confirmed_biller_result": "SUCCESS",
        "biller_result_confirmed_at": confirmed_at,
        "biller_result_source": "CALLBACK"
    }

    result = repository.record_confirmed_result(
        123,
        "SUCCESS",
        "STATUS_QUERY"
    )

    assert result["success"]
    assert result["duplicate"]

    assert result["source"] == "CALLBACK"
    assert result["confirmed_at"] == confirmed_at

    assert database.execute.call_count == 1


@pytest.mark.parametrize(
    ("existing", "incoming"),
    [
        ("SUCCESS", "FAILED"),
        ("FAILED", "SUCCESS")
    ]
)
def test_conflicting_result(
    database,
    existing,
    incoming
):

    database.execute.return_value.mappings.return_value.first.return_value = {
        "id": 123,
        "state": "UNKNOWN",
        "confirmed_biller_result": existing
    }

    with pytest.raises(
        ValueError,
        match="Conflicting confirmed biller result"
    ):
        repository.record_confirmed_result(
            123,
            incoming,
            "STATUS_QUERY"
        )

    assert database.execute.call_count == 1


@pytest.mark.parametrize(
    "result",
    ["UNKNOWN", "PENDING", "", None]
)
def test_invalid_result(database, result):

    with pytest.raises(
        ValueError,
        match="Biller result must be"
    ):
        repository.record_confirmed_result(
            123,
            result,
            "STATUS_QUERY"
        )

    database.execute.assert_not_called()


@pytest.mark.parametrize(
    "source",
    ["INVALID", "", None]
)
def test_invalid_source(database, source):

    with pytest.raises(
        ValueError,
        match="Invalid biller result source"
    ):
        repository.record_confirmed_result(
            123,
            "SUCCESS",
            source
        )

    database.execute.assert_not_called()


def test_record_missing_payment(database):

    database.execute.return_value.mappings.return_value.first.return_value = None

    with pytest.raises(
        ValueError,
        match="Payment not found"
    ):
        repository.record_confirmed_result(
            123,
            "SUCCESS",
            "CALLBACK"
        )


@pytest.mark.parametrize(
    "state",
    [
        "INITIATED",
        "FUNDS_HELD",
        "COMPLETED",
        "FAILED",
        "REJECTED",
        "REFUNDED"
    ]
)
def test_invalid_payment_state(database, state):

    database.execute.return_value.mappings.return_value.first.return_value = {
        "id": 123,
        "state": state,
        "confirmed_biller_result": None
    }

    with pytest.raises(
        ValueError,
        match="Payment is not ready"
    ):
        repository.record_confirmed_result(
            123,
            "SUCCESS",
            "CALLBACK"
        )

    assert database.execute.call_count == 1


def test_pending_resolutions(database):

    database.execute.return_value.mappings.return_value.all.return_value = [
        {
            "payment_id": 123,
            "state": "UNKNOWN",
            "confirmed_biller_result": "SUCCESS",
            "hold_status": "ACTIVE"
        },
        {
            "payment_id": 124,
            "state": "FAILED",
            "confirmed_biller_result": "FAILED",
            "hold_status": "RELEASED"
        }
    ]

    result = repository.get_pending_resolutions()

    assert len(result) == 2
    assert result[0]["payment_id"] == 123
    assert result[1]["payment_id"] == 124


def test_no_pending_resolutions(database):

    database.execute.return_value.mappings.return_value.all.return_value = []

    assert repository.get_pending_resolutions() == []


@pytest.mark.parametrize(
    "limit",
    [0, -1, 201, True, 1.5, "50", None]
)
def test_invalid_limit(database, limit):

    with pytest.raises(
        ValueError,
        match="Limit must be"
    ):
        repository.get_pending_resolutions(limit)

    database.execute.assert_not_called()