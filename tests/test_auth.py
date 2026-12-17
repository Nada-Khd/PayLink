
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import HTTPException

from app.auth import (
    JWT_ALGORITHM,
    JWT_SECRET,
    create_access_token,
    get_current_customer,
)


def test_create_access_token_returns_valid_token():
    token = create_access_token(123)

    payload = jwt.decode(
        token,
        JWT_SECRET,
        algorithms=[JWT_ALGORITHM],
    )

    assert payload["sub"] == "123"
    assert "iat" in payload
    assert "exp" in payload


def test_create_access_token_expires_after_30_minutes():
    token = create_access_token(123)

    payload = jwt.decode(
        token,
        JWT_SECRET,
        algorithms=[JWT_ALGORITHM],
    )

    issued_at = datetime.fromtimestamp(
        payload["iat"], UTC
    )
    expires_at = datetime.fromtimestamp(
        payload["exp"], UTC
    )

    assert expires_at - issued_at == timedelta(minutes=30)


def test_get_current_customer_rejects_invalid_token():
    class Credentials:
        credentials = "invalid.token.value"

    with pytest.raises(HTTPException) as error:
        get_current_customer(Credentials())

    assert error.value.status_code == 401


def test_get_current_customer_rejects_expired_token():
    expired_payload = {
        "sub": "123",
        "iat": datetime.now(UTC) - timedelta(hours=1),
        "exp": datetime.now(UTC) - timedelta(minutes=30),
    }

    expired_token = jwt.encode(
        expired_payload,
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    class Credentials:
        credentials = expired_token

    with pytest.raises(HTTPException) as error:
        get_current_customer(Credentials())

    assert error.value.status_code == 401


from unittest.mock import MagicMock


def mock_customer_database(monkeypatch, customer):
    connection = MagicMock()
    connection.__enter__.return_value = connection

    result = MagicMock()
    result.mappings.return_value.first.return_value = customer
    connection.execute.return_value = result

    monkeypatch.setattr(
        "app.auth.engine.connect",
        lambda: connection
    )


def test_valid_token_accepts_active_customer(monkeypatch):
    customer = {
        "id": 123,
        "full_name": "Test Customer",
        "phone": "01012345678",
        "role": "CUSTOMER",
        "status": "ACTIVE",
        "verification_level": "BASIC",
    }

    mock_customer_database(monkeypatch, customer)

    class Credentials:
        credentials = create_access_token(123)

    result = get_current_customer(Credentials())

    assert result["id"] == 123
    assert result["role"] == "CUSTOMER"


def test_valid_token_rejects_inactive_customer(monkeypatch):
    customer = {
        "id": 123,
        "full_name": "Test Customer",
        "phone": "01012345678",
        "role": "CUSTOMER",
        "status": "INACTIVE",
        "verification_level": "BASIC",
    }

    mock_customer_database(monkeypatch, customer)

    class Credentials:
        credentials = create_access_token(123)

    with pytest.raises(HTTPException) as error:
        get_current_customer(Credentials())

    assert error.value.status_code == 401


def test_valid_token_rejects_non_customer(monkeypatch):
    customer = {
        "id": 123,
        "full_name": "Test Admin",
        "phone": "01012345678",
        "role": "ADMIN",
        "status": "ACTIVE",
        "verification_level": "BASIC",
    }

    mock_customer_database(monkeypatch, customer)

    class Credentials:
        credentials = create_access_token(123)

    with pytest.raises(HTTPException) as error:
        get_current_customer(Credentials())

    assert error.value.status_code == 401


def test_valid_token_rejects_missing_customer(monkeypatch):
    mock_customer_database(monkeypatch, None)

    class Credentials:
        credentials = create_access_token(123)

    with pytest.raises(HTTPException) as error:
        get_current_customer(Credentials())

    assert error.value.status_code == 401

from app.auth import get_current_admin


def test_get_current_admin_accepts_active_admin(monkeypatch):
    admin = {
        "id": 900,
        "full_name": "Test Admin",
        "phone": "01000000000",
        "role": "ADMIN",
        "status": "ACTIVE",
    }

    mock_customer_database(monkeypatch, admin)

    class Credentials:
        credentials = create_access_token(900)

    result = get_current_admin(Credentials())

    assert result["id"] == 900
    assert result["role"] == "ADMIN"


def test_get_current_admin_rejects_customer(monkeypatch):
    customer = {
        "id": 123,
        "full_name": "Test Customer",
        "phone": "01012345678",
        "role": "CUSTOMER",
        "status": "ACTIVE",
    }

    mock_customer_database(monkeypatch, customer)

    class Credentials:
        credentials = create_access_token(123)

    with pytest.raises(HTTPException) as error:
        get_current_admin(Credentials())

    assert error.value.status_code == 403


def test_get_current_admin_rejects_blocked_admin(monkeypatch):
    admin = {
        "id": 900,
        "full_name": "Test Admin",
        "phone": "01000000000",
        "role": "ADMIN",
        "status": "BLOCKED",
    }

    mock_customer_database(monkeypatch, admin)

    class Credentials:
        credentials = create_access_token(900)

    with pytest.raises(HTTPException) as error:
        get_current_admin(Credentials())

    assert error.value.status_code == 403


def test_get_current_admin_rejects_invalid_token():
    class Credentials:
        credentials = "invalid.token.value"

    with pytest.raises(HTTPException) as error:
        get_current_admin(Credentials())

    assert error.value.status_code == 401


def test_get_current_admin_rejects_expired_token():
    expired_payload = {
        "sub": "900",
        "iat": datetime.now(UTC) - timedelta(hours=1),
        "exp": datetime.now(UTC) - timedelta(minutes=30),
    }

    expired_token = jwt.encode(
        expired_payload,
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    class Credentials:
        credentials = expired_token

    with pytest.raises(HTTPException) as error:
        get_current_admin(Credentials())

    assert error.value.status_code == 401
