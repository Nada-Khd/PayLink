from datetime import date
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.reconciliation import router as module

REPORT_URL = "/reconciliation/reports/1/2026-12-08"


def allow_access():
    return None


def deny_unauthenticated():
    raise HTTPException(
        status_code=401,
        detail="Authentication required.",
    )


def deny_unauthorized():
    raise HTTPException(
        status_code=403,
        detail="Access denied.",
    )


@pytest.fixture
def service(monkeypatch):
    service = MagicMock()

    monkeypatch.setattr(
        module,
        "PersistentReconciliationService",
        lambda: service,
    )

    return service


def create_client(authorize=allow_access):
    app = FastAPI()

    app.include_router(
        module.create_reconciliation_router(authorize)
    )

    return TestClient(app)


def test_existing_report(service):
    service.retrieve_report.return_value = {
        "report": {
            "id": 10,
            "biller_id": 1,
            "report_date": "2026-12-08",
            "matched_count": 2,
            "discrepancy_count": 1,
        },
        "items": [
            {
                "id": 1,
                "result": "STATE_MISMATCH",
            }
        ],
    }

    client = create_client()
    response = client.get(REPORT_URL)

    assert response.status_code == 200

    assert response.json() == (
        service.retrieve_report.return_value
    )

    service.retrieve_report.assert_called_once_with(
        1,
        date(2026, 12, 8),
    )


def test_missing_report(service):
    service.retrieve_report.return_value = None

    client = create_client()
    response = client.get(REPORT_URL)

    assert response.status_code == 404


@pytest.mark.parametrize(
    "url",
    [
        "/reconciliation/reports/0/2026-12-08",
        "/reconciliation/reports/-1/2026-12-08",
        "/reconciliation/reports/abc/2026-12-08",
        "/reconciliation/reports/1/invalid-date",
        "/reconciliation/reports/1/2026-02-30",
    ],
)
def test_invalid_parameters(service, url):
    client = create_client()
    response = client.get(url)

    assert response.status_code == 422

    service.retrieve_report.assert_not_called()


def test_unauthenticated_user(service):
    client = create_client(deny_unauthenticated)

    response = client.get(REPORT_URL)

    assert response.status_code == 401

    service.retrieve_report.assert_not_called()


def test_unauthorized_user(service):
    client = create_client(deny_unauthorized)

    response = client.get(REPORT_URL)

    assert response.status_code == 403

    service.retrieve_report.assert_not_called()


def test_default_access_is_blocked(service):
    app = FastAPI()

    app.include_router(
        module.create_reconciliation_router()
    )

    client = TestClient(app)
    response = client.get(REPORT_URL)

    assert response.status_code == 503

    service.retrieve_report.assert_not_called()