
from decimal import Decimal
from unittest.mock import patch

from app.auth import create_access_token, get_current_customer
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_inquiry_requires_authentication():
    response = client.post(
        "/inquiries",
        json={
            "service_id": 1,
            "input_values": {
                "account_number": "123456"
            }
        }
    )

    assert response.status_code == 401


def test_inquiry_rejects_invalid_token():
    response = client.post(
        "/inquiries",
        headers={"Authorization": "Bearer invalid.token"},
        json={
            "service_id": 1,
            "input_values": {
                "account_number": "123456"
            }
        }
    )

    assert response.status_code == 401


@patch("app.billers.inquiry_api.create_bill_inquiry")
def test_authenticated_customer_can_create_inquiry(
    mock_create_inquiry,
    monkeypatch
):
    customer = {
        "id": 5,
        "full_name": "Test Customer",
        "phone": "01012345678",
        "role": "CUSTOMER",
        "status": "ACTIVE",
        "verification_level": "BASIC",
    }

    monkeypatch.setattr(
        "app.auth.engine.connect",
        lambda: mock_database_connection(customer)
    )

    mock_create_inquiry.return_value = {
        "id": 10,
        "amount_due": Decimal("100.00"),
        "fee": Decimal("2.50"),
        "total": Decimal("102.50"),
        "status": "OK",
    }

    token = create_access_token(5)

    response = client.post(
        "/inquiries",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "service_id": 1,
            "input_values": {
                "account_number": "123456"
            }
        }
    )

    assert response.status_code == 201
    assert response.json()["id"] == 10
    assert response.json()["amount_due"] == "100.00"
    assert response.json()["fee"] == "2.50"
    assert response.json()["total"] == "102.50"

    mock_create_inquiry.assert_called_once_with(
        customer_id=5,
        service_id=1,
        input_values={"account_number": "123456"}
    )


def mock_database_connection(customer):
    from unittest.mock import MagicMock

    connection = MagicMock()
    connection.__enter__.return_value = connection

    result = MagicMock()
    result.mappings.return_value.first.return_value = customer
    connection.execute.return_value = result

    return connection





def test_inquiry_rejects_invalid_request_body():
    app.dependency_overrides[get_current_customer] = lambda: {
        "id": 5,
        "full_name": "Test Customer",
        "phone": "01012345678",
        "role": "CUSTOMER",
        "status": "ACTIVE",
        "verification_level": "BASIC",
    }

    try:
        response = client.post(
            "/inquiries",
            json={
                "service_id": -1,
                "input_values": {}
            }
        )

        assert response.status_code == 422

    finally:
        app.dependency_overrides.clear()
