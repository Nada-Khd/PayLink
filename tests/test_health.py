from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.main import app

client = TestClient(app)


def test_home():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to PayLink"
    }


def test_health():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_database_health_connected():
    response = client.get("/db-health")

    assert response.status_code == 200
    assert response.json() == {"database": "connected"}


def test_database_health_connection_failure():
    with patch("app.main.engine.connect") as connect:
        connect.side_effect = SQLAlchemyError(
            "Database unavailable"
        )

        response = client.get("/db-health")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Database connection failed"
    }


def test_database_health_unexpected_response():
    with patch("app.main.engine.connect") as connect:
        connection = connect.return_value.__enter__.return_value
        connection.execute.return_value.scalar.return_value = 0

        response = client.get("/db-health")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Unexpected database response"
    }