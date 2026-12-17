from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from app import accounts_api
from app.auth import get_current_customer
from app.main import app

client = TestClient(app)

CUSTOMER = {
    "id": 123,
    "full_name": "Test Customer",
    "phone": "01012345678",
    "role": "CUSTOMER",
    "status": "ACTIVE",
    "verification_level": "BASIC",
}


def setup_customer():
    app.dependency_overrides[get_current_customer] = setup_customer
    return CUSTOMER


def teardown_function():
    app.dependency_overrides.clear()


def test_register_customer_success(monkeypatch):
    monkeypatch.setattr(
        accounts_api,
        "register_customer",
        lambda **kwargs: {
            "success": True,
            "user_id": 123,
            "message": "Customer registered successfully.",
        },
    )

    response = client.post(
        "/auth/register",
        json={
            "full_name": "Test Customer",
            "phone": "01012345678",
            "password": "password123",
        },
    )

    assert response.status_code == 201
    assert response.json()["success"] is True


def test_register_rejects_short_password():
    response = client.post(
        "/auth/register",
        json={
            "full_name": "Test Customer",
            "phone": "01012345678",
            "password": "123",
        },
    )

    assert response.status_code == 422


def test_login_success(monkeypatch):
    monkeypatch.setattr(
        accounts_api,
        "login_customer",
        lambda **kwargs: {
            "success": True,
            "user_id": 123,
            "access_token": "test-token",
            "token_type": "bearer",
        },
    )

    response = client.post(
        "/auth/login",
        json={
            "phone": "01012345678",
            "password": "password123",
        },
    )

    assert response.status_code == 200
    assert response.json()["access_token"] == "test-token"


def test_login_rejects_wrong_credentials(monkeypatch):
    monkeypatch.setattr(
        accounts_api,
        "login_customer",
        lambda **kwargs: {
            "success": False,
            "message": "Phone number or password is incorrect.",
        },
    )

    response = client.post(
        "/auth/login",
        json={
            "phone": "01012345678",
            "password": "wrongpassword",
        },
    )

    assert response.status_code == 401


def test_wallet_balance_requires_authentication():
    response = client.get("/wallet/balance")

    assert response.status_code == 401


def test_wallet_balance_success(monkeypatch):
    app.dependency_overrides[get_current_customer] = setup_customer

    monkeypatch.setattr(
        accounts_api,
        "get_wallet_balance",
        lambda user_id: {
            "success": True,
            "wallet_id": 1,
            "account_code": "CUS123",
            "currency": "EGP",
            "available_balance": Decimal("500.00"),
            "held_balance": Decimal("20.00"),
        },
    )

    response = client.get("/wallet/balance")

    assert response.status_code == 200
    assert response.json()["available_balance"] == "500.00"
    assert response.json()["held_balance"] == "20.00"


def test_wallet_transactions_success(monkeypatch):
    app.dependency_overrides[get_current_customer] = setup_customer

    monkeypatch.setattr(
        accounts_api,
        "get_wallet_transactions",
        lambda user_id, limit: {
            "success": True,
            "count": 1,
            "transactions": [
                {
                    "id": 1,
                    "payment_id": None,
                    "entry_type": "TOPUP",
                    "available_delta": Decimal("100.00"),
                    "held_delta": Decimal("0.00"),
                    "description": "Card top-up",
                    "created_at": datetime(
                        2026, 12, 13, tzinfo=UTC
                    ),
                }
            ],
        },
    )

    response = client.get("/wallet/transactions?limit=10")

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["transactions"][0]["entry_type"] == "TOPUP"
    assert response.json()["transactions"][0]["available_delta"] == "100.00"


def test_wallet_top_up_success(monkeypatch):
    app.dependency_overrides[get_current_customer] = setup_customer

    monkeypatch.setattr(
        accounts_api,
        "top_up_wallet",
        lambda **kwargs: {
            "success": True,
            "duplicate": False,
            "message": "Wallet topped up successfully.",
            "reference": "TOPUP-TEST",
            "amount": Decimal("100.00"),
        },
    )

    response = client.post(
        "/wallet/top-ups",
        json={
            "amount": "100.00",
            "method": "CARD",
            "idempotency_key": "test-topup-001",
        },
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["amount"] == "100.00"


def test_wallet_top_up_rejects_invalid_amount():
    app.dependency_overrides[get_current_customer] = setup_customer

    response = client.post(
        "/wallet/top-ups",
        json={
            "amount": "-10.00",
            "method": "CARD",
            "idempotency_key": "test-topup-002",
        },
    )

    assert response.status_code == 422
