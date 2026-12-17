from unittest.mock import patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.accounts_api import wallet_router
from app.auth import get_current_customer


@pytest.mark.parametrize("method,agent_id,token,expected", [
    ("AGENT_CASH", 7, None, 401),
    ("AGENT_CASH", 8, "valid", 403),
    ("AGENT_CASH", 7, "invalid", 401),
    ("AGENT_CASH", None, "valid", 200),
    ("AGENT_CASH", 7, "valid", 200),
    ("CARD", 7, None, 400),
    ("CARD", None, "valid", 400),
    ("CARD", None, None, 200),
])
def test_cash_topup_authorization(method, agent_id, token, expected):
    app = FastAPI()
    app.include_router(wallet_router)
    app.dependency_overrides[get_current_customer] = lambda: {"id": 42}

    def authenticate(value):
        if value != "valid":
            raise HTTPException(401, "Invalid token")
        return 7

    with patch("app.accounts_api.get_authenticated_agent_id", side_effect=authenticate), \
         patch("app.accounts_api.top_up_wallet", return_value={"success": True}) as topup:
        response = TestClient(app).post("/wallet/top-ups", json={
            "amount": "100.00", "method": method, "agent_id": agent_id,
            "idempotency_key": "test-key",
        }, headers={} if token is None else {"X-Agent-Token": token})
        assert response.status_code == expected, response.text
        if expected == 200:
            topup.assert_called_once()
            assert topup.call_args.kwargs["agent_id"] == (7 if method == "AGENT_CASH" else None)
        else:
            topup.assert_not_called()
