from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.admin_login import login_admin
from app.agents import create_agent
from app.auth import get_current_admin
from app.verification import upgrade_customer_to_verified

admin_router = APIRouter(tags=["Administration"])


class AdminLoginRequest(BaseModel):
    phone: str
    password: str


class CreateAgentRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=30)
    password: str = Field(min_length=8)
    commission_rate: Decimal = Field(ge=0, le=1)
    shop_name: str | None = None
    email: str | None = None


class VerifyCustomerRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@admin_router.post("/auth/admin/login")
def admin_login_endpoint(request: AdminLoginRequest):
    result = login_admin(request.phone, request.password)

    if not result["success"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=result["message"],
        )

    return result


@admin_router.post("/admin/agents", status_code=status.HTTP_201_CREATED)
def create_agent_endpoint(
    request: CreateAgentRequest,
    current_admin: Annotated[dict, Depends(get_current_admin)],
):
    try:
        result = create_agent(
            full_name=request.full_name,
            phone=request.phone,
            password=request.password,
            commission_rate=request.commission_rate,
            admin_id=current_admin["id"],
            shop_name=request.shop_name,
            email=request.email,
        )
        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@admin_router.post("/admin/customers/{customer_id}/verify")
def verify_customer_endpoint(
    customer_id: int,
    request: VerifyCustomerRequest,
    current_admin: Annotated[dict, Depends(get_current_admin)],
):
    try:
        return upgrade_customer_to_verified(
            customer_id=customer_id,
            admin_id=current_admin["id"],
            reason=request.reason,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
