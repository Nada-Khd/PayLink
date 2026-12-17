
from unittest.mock import MagicMock

import bcrypt
import pytest
from sqlalchemy.exc import IntegrityError

from app import login, registration

# -------------------------
# Registration validation
# -------------------------

def test_registration_rejects_empty_name():
    with pytest.raises(ValueError, match="Full name is required"):
        registration.register_customer("", "01012345678", "password123")


def test_registration_rejects_empty_phone():
    with pytest.raises(ValueError, match="Phone number is required"):
        registration.register_customer("Test User", "", "password123")


def test_registration_rejects_short_password():
    with pytest.raises(ValueError, match="at least 8 characters"):
        registration.register_customer("Test User", "01012345678", "123")


def test_registration_rejects_invalid_email():
    with pytest.raises(ValueError, match="valid email"):
        registration.register_customer(
            "Test User", "01012345678", "password123", "invalid-email"
        )


# -------------------------
# Registration database
# -------------------------

def test_registration_creates_customer_and_wallet(monkeypatch):
    fake_engine = MagicMock()
    fake_connection = MagicMock()

    fake_engine.begin.return_value.__enter__.return_value = fake_connection

    fake_result = MagicMock()
    fake_result.scalar_one.return_value = 123

    fake_connection.execute.return_value = fake_result

    monkeypatch.setattr(registration, "engine", fake_engine)

    result = registration.register_customer(
        "Test User",
        "01012345678",
        "password123"
    )

    assert result["success"] is True
    assert result["user_id"] == 123

    # First query creates the customer.
    # Second query creates the wallet.
    assert fake_connection.execute.call_count == 2

    first_query = str(fake_connection.execute.call_args_list[0][0][0])
    second_query = str(fake_connection.execute.call_args_list[1][0][0])

    assert "INSERT INTO users" in first_query
    assert "INSERT INTO wallets" in second_query


def test_registration_handles_duplicate_account(monkeypatch):
    fake_engine = MagicMock()
    fake_connection = MagicMock()

    fake_engine.begin.return_value.__enter__.return_value = fake_connection

    fake_connection.execute.side_effect = IntegrityError(
        "INSERT INTO users",
        {},
        Exception("Duplicate phone")
    )

    monkeypatch.setattr(registration, "engine", fake_engine)

    with pytest.raises(ValueError, match="Registration failed"):
        registration.register_customer(
            "Test User",
            "01012345678",
            "password123"
        )


# -------------------------
# Login tests
# -------------------------

def make_fake_user(password="password123", status="ACTIVE"):
    password_hash = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")

    return {
        "id": 123,
        "full_name": "Test User",
        "phone": "01012345678",
        "password_hash": password_hash,
        "status": status,
        "role": "CUSTOMER",
        "verification_level": "BASIC"
    }


def mock_login_database(monkeypatch, user):
    fake_engine = MagicMock()
    fake_connection = MagicMock()

    fake_engine.connect.return_value.__enter__.return_value = fake_connection

    fake_result = MagicMock()
    fake_result.mappings.return_value.first.return_value = user

    fake_connection.execute.return_value = fake_result

    monkeypatch.setattr(login, "engine", fake_engine)


def test_login_success(monkeypatch):
    mock_login_database(monkeypatch, make_fake_user())

    result = login.login_customer("01012345678", "password123")

    assert result["success"] is True
    assert result["user_id"] == 123
    assert result["verification_level"] == "BASIC"


def test_login_rejects_wrong_password(monkeypatch):
    mock_login_database(monkeypatch, make_fake_user())

    result = login.login_customer("01012345678", "wrongpassword")

    assert result["success"] is False


def test_login_rejects_inactive_account(monkeypatch):
    mock_login_database(
        monkeypatch,
        make_fake_user(status="BLOCKED")
    )

    result = login.login_customer("01012345678", "password123")

    assert result["success"] is False
    assert result["message"] == "Your account is not active."


def test_login_rejects_unknown_user(monkeypatch):
    mock_login_database(monkeypatch, None)

    result = login.login_customer("01099999999", "password123")

    assert result["success"] is False
