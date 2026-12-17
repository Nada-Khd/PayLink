from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app import agents


def test_create_agent_success(monkeypatch):
    fake_engine = MagicMock()
    connection = MagicMock()
    fake_engine.begin.return_value.__enter__.return_value = connection

    admin_result = MagicMock()
    user_result = MagicMock()
    user_result.scalar_one.return_value = 201

    agent_result = MagicMock()
    agent_result.scalar_one.return_value = 301

    connection.execute.side_effect = [
        admin_result,
        user_result,
        agent_result,
        MagicMock()
    ]

    monkeypatch.setattr(agents, "engine", fake_engine)

    result = agents.create_agent(
        full_name="Test Agent",
        phone="01012345678",
        password="password123",
        commission_rate="0.40",
        admin_id=1,
        shop_name="Test Shop"
    )

    assert result["success"] is True
    assert result["user_id"] == 201
    assert result["agent_id"] == 301
    assert result["account_code"].startswith("AGT")
    assert connection.execute.call_count == 4

    queries = [
        str(call[0][0])
        for call in connection.execute.call_args_list
    ]

    assert "role = 'ADMIN'" in queries[0]
    assert "INSERT INTO dbo.users" in queries[1]
    assert "INSERT INTO dbo.agents" in queries[2]
    assert "INSERT INTO dbo.wallets" in queries[3]


def test_create_agent_rejects_non_admin(monkeypatch):
    fake_engine = MagicMock()
    connection = MagicMock()
    fake_engine.begin.return_value.__enter__.return_value = connection

    connection.execute.return_value.first.return_value = None
    monkeypatch.setattr(agents, "engine", fake_engine)

    with pytest.raises(ValueError, match="Only an active admin"):
        agents.create_agent(
            "Test Agent",
            "01012345678",
            "password123",
            "0.40",
            1
        )

    assert connection.execute.call_count == 1


@pytest.mark.parametrize("rate", ["-0.01", "1.01", "NaN", "Infinity", "invalid"])
def test_create_agent_rejects_invalid_commission_rate(rate):
    with pytest.raises(ValueError):
        agents.create_agent(
            "Test Agent",
            "01012345678",
            "password123",
            rate,
            1
        )


def test_create_agent_rejects_short_password():
    with pytest.raises(ValueError, match="at least 8 characters"):
        agents.create_agent(
            "Test Agent",
            "01012345678",
            "short",
            "0.40",
            1
        )


def test_create_agent_handles_duplicate_phone_or_email(monkeypatch):
    fake_engine = MagicMock()
    connection = MagicMock()
    fake_engine.begin.return_value.__enter__.return_value = connection

    connection.execute.side_effect = IntegrityError(
        "INSERT INTO users",
        {},
        Exception("Duplicate phone")
    )

    monkeypatch.setattr(agents, "engine", fake_engine)

    with pytest.raises(ValueError, match="Agent creation failed"):
        agents.create_agent(
            "Test Agent",
            "01012345678",
            "password123",
            "0.40",
            1
        )
