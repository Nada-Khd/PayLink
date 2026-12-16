from unittest.mock import Mock

import pytest

from app.database import configure_sql_server_connection


def test_configure_sql_server_connection():
    connection = Mock()
    cursor = connection.cursor.return_value

    configure_sql_server_connection(connection, None)

    connection.cursor.assert_called_once_with()
    cursor.execute.assert_called_once()

    sql = cursor.execute.call_args.args[0]

    expected_settings = [
        "SET QUOTED_IDENTIFIER ON",
        "SET ANSI_NULLS ON",
        "SET ANSI_PADDING ON",
        "SET ANSI_WARNINGS ON",
        "SET CONCAT_NULL_YIELDS_NULL ON",
        "SET ARITHABORT ON",
        "SET NUMERIC_ROUNDABORT OFF",
    ]

    for setting in expected_settings:
        assert setting in sql

    cursor.close.assert_called_once_with()


def test_configure_sql_server_connection_closes_cursor_on_failure():
    connection = Mock()
    cursor = connection.cursor.return_value

    cursor.execute.side_effect = RuntimeError(
        "SQL configuration failed"
    )

    with pytest.raises(
        RuntimeError,
        match="SQL configuration failed",
    ):
        configure_sql_server_connection(connection, None)

    cursor.close.assert_called_once_with()