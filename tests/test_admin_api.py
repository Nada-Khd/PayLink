from fastapi.testclient import TestClient

from app import admin_api
from app.auth import get_current_admin
from app.main import app

client = TestClient(app)

ADMIN = {
    "id": 900,
    "full_name": "Test Admin",
    "phone": "01000000000",
    "role": "ADMIN",
    "status": "ACTIVE",
}


def setup_admin():
    return ADMIN


def teardown_function():
    app.dependency_overrides.clear()


def test_admin_login_success(monkeypatch):
    monkeypatch.setattr(
        admin_api,
        "login_admin",
        lambda phone, password: {
            "success": True,
            "user_id": 900,
            "access_token": "admin-test-token",
            "token_type": "bearer",
        },
    )

    response = client.post(
        "/auth/admin/login",
        json={"phone": "01000000000", "password": "password123"},
    )

    assert response.status_code == 200
    assert response.json()["access_token"] == "admin-test-token"


def test_admin_login_rejects_wrong_password(monkeypatch):
    monkeypatch.setattr(
        admin_api,
        "login_admin",
        lambda phone, password: {
            "success": False,
            "message": "Phone number or password is incorrect.",
        },
    )

    response = client.post(
        "/auth/admin/login",
        json={"phone": "01000000000", "password": "wrongpassword"},
    )

    assert response.status_code == 401


def test_create_agent_requires_admin():
    response = client.post(
        "/admin/agents",
        json={
            "full_name": "Test Agent",
            "phone": "01011111111",
            "password": "password123",
            "commission_rate": "0.05",
        },
    )

    assert response.status_code == 401


def test_create_agent_success(monkeypatch):
    app.dependency_overrides[get_current_admin] = setup_admin

    def fake_create_agent(**kwargs):
        assert kwargs["admin_id"] == 900
        return {
            "success": True,
            "user_id": 901,
            "agent_id": 10,
            "message": "Agent created successfully.",
        }

    monkeypatch.setattr(admin_api, "create_agent", fake_create_agent)

    response = client.post(
        "/admin/agents",
        json={
            "full_name": "Test Agent",
            "phone": "01011111111",
            "password": "password123",
            "commission_rate": "0.05",
        },
    )

    assert response.status_code == 201
    assert response.json()["success"] is True


def test_create_agent_does_not_accept_admin_id_from_request(monkeypatch):
    app.dependency_overrides[get_current_admin] = setup_admin

    def fake_create_agent(**kwargs):
        assert kwargs["admin_id"] == 900
        return {"success": True}

    monkeypatch.setattr(admin_api, "create_agent", fake_create_agent)

    response = client.post(
        "/admin/agents",
        json={
            "full_name": "Test Agent",
            "phone": "01011111111",
            "password": "password123",
            "commission_rate": "0.05",
            "admin_id": 12345,
        },
    )

    assert response.status_code == 201


def test_verify_customer_requires_admin():
    response = client.post(
        "/admin/customers/123/verify",
        json={"reason": "Identity documents checked"},
    )

    assert response.status_code == 401


def test_verify_customer_success(monkeypatch):
    app.dependency_overrides[get_current_admin] = setup_admin

    def fake_verify(customer_id, admin_id, reason):
        assert customer_id == 123
        assert admin_id == 900
        assert reason == "Identity documents checked"
        return {
            "success": True,
            "customer_id": customer_id,
            "verification_level": "VERIFIED",
        }

    monkeypatch.setattr(
        admin_api,
        "upgrade_customer_to_verified",
        fake_verify,
    )

    response = client.post(
        "/admin/customers/123/verify",
        json={"reason": "Identity documents checked"},
    )

    assert response.status_code == 200
    assert response.json()["verification_level"] == "VERIFIED"


def test_verify_customer_rejects_empty_reason():
    app.dependency_overrides[get_current_admin] = setup_admin

    response = client.post(
        "/admin/customers/123/verify",
        json={"reason": ""},
    )

    assert response.status_code == 422
