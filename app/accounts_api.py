from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.auth import get_current_customer
from app.login import login_customer
from app.registration import register_customer
from app.staff_auth import get_authenticated_agent_id
from app.wallet import (
    get_wallet_balance,
    get_wallet_transactions,
    top_up_wallet,
)

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])
wallet_router = APIRouter(prefix="/wallet", tags=["Wallet"])


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=30)
    password: str = Field(min_length=8)
    email: str | None = None


class LoginRequest(BaseModel):
    phone: str
    password: str


class TopUpRequest(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method: Literal["CARD", "AGENT_CASH"]
    idempotency_key: str = Field(min_length=1, max_length=150)
    agent_id: int | None = Field(default=None, gt=0)


def serialize_data(value):
    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, dict):
        return {
            key: serialize_data(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [serialize_data(item) for item in value]

    return value


@auth_router.post("/register", status_code=status.HTTP_201_CREATED)
def register_endpoint(request: RegisterRequest):
    try:
        result = register_customer(
            full_name=request.full_name,
            phone=request.phone,
            password=request.password,
            email=request.email,
        )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@auth_router.post("/login")
def login_endpoint(request: LoginRequest):
    result = login_customer(
        phone=request.phone,
        password=request.password,
    )

    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=result["message"],
        )

    return result


@wallet_router.get("/balance")
def wallet_balance_endpoint(
    current_customer: dict = Depends(get_current_customer),  # noqa: B008
):
    result = get_wallet_balance(current_customer["id"])

    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=result["message"],
        )

    return serialize_data(result)


@wallet_router.get("/transactions")
def wallet_transactions_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    current_customer: dict = Depends(get_current_customer),  # noqa: B008
):
    result = get_wallet_transactions(
        user_id=current_customer["id"],
        limit=limit,
    )

    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["message"],
        )

    return serialize_data(result)


@wallet_router.post("/top-ups")
def wallet_top_up_endpoint(
    request: TopUpRequest,
    current_customer: dict = Depends(get_current_customer),  # noqa: B008
    agent_token: str | None = Header(default=None, alias="X-Agent-Token"),
):
    agent_id = None
    if request.method == "AGENT_CASH":
        if not agent_token:
            raise HTTPException(401, "Agent authentication required.")
        agent_id = get_authenticated_agent_id(agent_token)
        if request.agent_id is not None and request.agent_id != agent_id:
            raise HTTPException(403, "Agent identity does not match token.")
    elif request.agent_id is not None or agent_token is not None:
        raise HTTPException(400, "Agent identity is only allowed for cash top-ups.")

    result = top_up_wallet(
        user_id=current_customer["id"],
        amount=request.amount,
        method=request.method,
        idempotency_key=request.idempotency_key,
        agent_id=agent_id,
    )

    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["message"],
        )

    return serialize_data(result)
