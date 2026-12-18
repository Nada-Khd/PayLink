from unittest.mock import MagicMock, patch

import pytest

from app.payments import payment_repository


@pytest.mark.parametrize(
    ("rowcount", "expected"),
    [
        (1, True),
        (0, False),
    ]
)
def test_record_unresolved_query(rowcount, expected):

    connection = MagicMock()

    connection.execute.return_value.rowcount = rowcount

    with patch.object(
        payment_repository.engine,
        "begin"
    ) as begin:

        begin.return_value.__enter__.return_value = connection

        result = payment_repository.record_unresolved_query(123)

    assert result is expected

    connection.execute.assert_called_once()

    args = connection.execute.call_args.args

    query = str(args[0])

    assert args[1] == {"payment_id": 123}

    assert "query_attempts = query_attempts + 1" in query
    assert "DATEADD(MINUTE, 5" in query
    assert "DATEADD(MINUTE, 15" in query
    assert "ELSE NULL" in query
    assert "state = 'UNKNOWN'" in query
    assert "query_attempts < 3" in query
    assert "next_query_at IS NOT NULL" in query
    assert "next_query_at <= SYSUTCDATETIME()" in query


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ((123,), True),
        (None, False),
    ]
)
def test_is_unknown_query_due(row, expected):

    connection = MagicMock()

    connection.execute.return_value.first.return_value = row

    with patch.object(
        payment_repository.engine,
        "connect"
    ) as connect:

        connect.return_value.__enter__.return_value = connection

        result = payment_repository.is_unknown_query_due(123)

    assert result is expected

    args = connection.execute.call_args.args

    query = str(args[0])

    assert args[1] == {"payment_id": 123}
    assert "state = 'UNKNOWN'" in query
    assert "query_attempts < 3" in query
    assert "next_query_at IS NOT NULL" in query
    assert "next_query_at <= SYSUTCDATETIME()" in query


@pytest.mark.parametrize(
    "limit",
    [0, -1, 201, True, None, "50", 1.5]
)
def test_invalid_due_query_limit(limit):

    with pytest.raises(ValueError):
        payment_repository.get_due_unknown_payments(limit)


def test_get_due_unknown_payments():

    connection = MagicMock()

    connection.execute.return_value.mappings.return_value.all.return_value = [
        {
            "id": 123,
            "state": "UNKNOWN",
            "query_attempts": 0
        },
        {
            "id": 456,
            "state": "UNKNOWN",
            "query_attempts": 2
        }
    ]

    with patch.object(
        payment_repository.engine,
        "connect"
    ) as connect:

        connect.return_value.__enter__.return_value = connection

        result = payment_repository.get_due_unknown_payments(10)

    assert len(result) == 2

    assert result[0]["id"] == 123
    assert result[1]["id"] == 456

    args = connection.execute.call_args.args

    query = str(args[0])

    assert args[1] == {"limit": 10}
    assert "state = 'UNKNOWN'" in query
    assert "query_attempts < 3" in query
    assert "next_query_at <= SYSUTCDATETIME()" in query
    assert "ORDER BY next_query_at ASC" in query