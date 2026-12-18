from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.accounts_api import serialize_data
from app.auth import get_current_customer
from app.billers.inquiry_service import run_inquiry
from app.payments.inquiry_service import create_bill_inquiry

router = APIRouter(tags=["Bill Inquiry"])

Customer = Annotated[dict, Depends(get_current_customer)]


class InquiryRequest(BaseModel):
    service_id: int = Field(gt=0)
    input_values: dict


@router.post("/inquiries", status_code=201)
def create_legacy_inquiry(
    body: InquiryRequest,
    customer: Customer,
):
    try:
        inquiry = create_bill_inquiry(
            customer_id=customer["id"],
            service_id=body.service_id,
            input_values=body.input_values,
        )

        if inquiry is None:
            raise HTTPException(
                status_code=500,
                detail="Inquiry could not be retrieved.",
            )

        return serialize_data(inquiry)

    except (ValueError, TypeError) as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error


@router.post("/api/inquiries")
def create_inquiry(
    body: InquiryRequest,
    customer: Customer,
):
    result = run_inquiry(
        customer["id"],
        body.service_id,
        body.input_values,
    )

    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail=result.get("message", "Inquiry failed."),
        )

    return serialize_data(result)