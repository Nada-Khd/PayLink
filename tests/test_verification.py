
from unittest.mock import MagicMock, patch

import pytest

from app.verification import upgrade_customer_to_verified


@patch("app.verification.engine")
def test_upgrade_customer_success(mock_engine):
    connection = MagicMock()
    mock_engine.begin.return_value.__enter__.return_value = connection

    # First query: active admin exists.
    # Second query: customer exists and is BASIC.
    admin_result = MagicMock()
    customer_result = MagicMock()

    customer_result.mappings.return_value.first.return_value = {
        "id": 10,
        "verification_level": "BASIC"
    }

    connection.execute.side_effect = [
        admin_result,
        customer_result,
        MagicMock(),
        MagicMock()
    ]

    result = upgrade_customer_to_verified(
        customer_id=10,
        admin_id=1,
        reason="Identity documents approved"
    )

    assert result["success"] is True
    assert result["verification_level"] == "VERIFIED"

    # Four database operations: admin check, customer check,
    # customer update, and audit log insert.
    assert connection.execute.call_count == 4


@patch("app.verification.engine")
def test_upgrade_rejects_non_admin(mock_engine):
    connection = MagicMock()
    mock_engine.begin.return_value.__enter__.return_value = connection

    connection.execute.return_value.first.return_value = None

    with pytest.raises(ValueError, match="Only an active admin"):
        upgrade_customer_to_verified(
            customer_id=10,
            admin_id=1,
            reason="Approved"
        )


@patch("app.verification.engine")
def test_upgrade_rejects_missing_customer(mock_engine):
    connection = MagicMock()
    mock_engine.begin.return_value.__enter__.return_value = connection

    admin_result = MagicMock()
    customer_result = MagicMock()

    customer_result.mappings.return_value.first.return_value = None

    connection.execute.side_effect = [
        admin_result,
        customer_result
    ]

    with pytest.raises(ValueError, match="Customer account was not found"):
        upgrade_customer_to_verified(
            customer_id=10,
            admin_id=1,
            reason="Approved"
        )


def test_upgrade_rejects_missing_reason():
    with pytest.raises(ValueError, match="reason is required"):
        upgrade_customer_to_verified(
            customer_id=10,
            admin_id=1,
            reason=""
        )


@patch("app.verification.engine")
def test_already_verified_customer(mock_engine):
    connection = MagicMock()
    mock_engine.begin.return_value.__enter__.return_value = connection

    admin_result = MagicMock()
    customer_result = MagicMock()

    customer_result.mappings.return_value.first.return_value = {
        "id": 10,
        "verification_level": "VERIFIED"
    }

    connection.execute.side_effect = [
        admin_result,
        customer_result
    ]

    result = upgrade_customer_to_verified(
        customer_id=10,
        admin_id=1,
        reason="Already approved"
    )

    assert result["success"] is True
    assert result["message"] == "Customer is already verified."

    # No update or audit insert should happen.
    assert connection.execute.call_count == 2
