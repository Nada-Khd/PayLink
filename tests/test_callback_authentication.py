from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.billers.callbacks import create_topupnet_callback_router


@pytest.mark.parametrize("secret,supplied,expected", [
    ("test-secret", None, 401),
    ("test-secret", "wrong", 401),
    ("test-secret", "test-secret", 200),
    (None, "test-secret", 503),
])
def test_callback_authentication(monkeypatch, secret, supplied, expected):
    if secret is None:
        monkeypatch.delenv("TOPUPNET_CALLBACK_SECRET", raising=False)
    else:
        monkeypatch.setenv("TOPUPNET_CALLBACK_SECRET", secret)
    handler = Mock(return_value={"success": True})
    app = FastAPI()
    app.include_router(create_topupnet_callback_router(handler))
    headers = {} if supplied is None else {"X-TopUpNet-Secret": supplied}
    response = TestClient(app).post("/callbacks/topupnet", headers=headers, json={
        "externalReference": "EXT-1", "clientReference": "PAY-1", "status": "SUCCESS",
    })
    assert response.status_code == expected
    if expected == 200:
        handler.assert_called_once()
    else:
        handler.assert_not_called()
