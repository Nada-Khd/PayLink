import asyncio
import hashlib
import hmac
import json
import os
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="ElectroCo Mock Server")

SECRET = os.getenv(
    "ELECTROCO_SIGNING_SECRET",
    "electroco-test-secret"
)

BILL_AMOUNT_PIASTERS = 100000

PAYMENT_RECORDS = {}


async def verify_signature(request: Request, payload: dict):
    received_signature = request.headers.get("X-Signature")

    if not received_signature:
        raise HTTPException(
            status_code=401,
            detail="Missing signature."
        )

    body = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":")
    )

    expected_signature = hmac.new(
        SECRET.encode("utf-8"),
        body.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(
        received_signature,
        expected_signature
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid signature."
        )


@app.get("/")
def home():
    return {
        "message": "ElectroCo mock server is running."
    }


@app.post("/v2/inquiries")
async def inquiry(request: Request):
    payload = await request.json()
    await verify_signature(request, payload)

    account = payload.get("accountNumber")

    if not account:
        return JSONResponse(
            status_code=400,
            content={
                "status": "FAILED",
                "message": "Account number is required."
            }
        )

    if account == "FAIL":
        return {
            "status": "FAILED",
            "message": "Account was not found."
        }

    return {
        "status": "SUCCESS",
        "message": "Inquiry successful.",
        "reference": "ELEC-INQ-001",
        "billAmountPiasters": BILL_AMOUNT_PIASTERS
    }


@app.post("/v2/payments")
async def payment(request: Request):
    payload = await request.json()
    await verify_signature(request, payload)

    account = payload.get("accountNumber")
    amount = payload.get("amount")
    client_reference = payload.get("clientReference")

    if (
        not isinstance(account, str)
        or not account.strip()
        or not isinstance(client_reference, str)
        or not client_reference.strip()
        or amount is None
    ):
        return JSONResponse(
            status_code=400,
            content={
                "status": "FAILED",
                "message": "Missing payment information."
            }
        )

    existing = PAYMENT_RECORDS.get(client_reference)

    if existing is not None:

        if (
            existing["accountNumber"] != account
            or existing["amount"] != amount
        ):
            return JSONResponse(
                status_code=409,
                content={
                    "status": "FAILED",
                    "message": "Conflicting payment reference."
                }
            )

        return JSONResponse(
            status_code=(
                400 if existing["status"] == "FAILED" else 200
            ),
            content=existing
        )

    failure_message = None

    if account in {"FAIL", "TIMEOUT_FAIL"}:
        failure_message = "Payment rejected."

    elif (
        not isinstance(amount, int)
        or isinstance(amount, bool)
        or amount <= 0
    ):
        failure_message = "Invalid amount in piasters."

    elif amount > BILL_AMOUNT_PIASTERS:
        failure_message = "Amount exceeds the bill."

    if failure_message is not None:

        record = {
            "status": "FAILED",
            "message": failure_message,
            "clientReference": client_reference,
            "accountNumber": account,
            "amount": amount
        }

    elif account == "TIMEOUT_PENDING":

        record = {
            "status": "PENDING",
            "message": "Payment is still processing.",
            "clientReference": client_reference,
            "accountNumber": account,
            "amount": amount
        }

    else:

        record = {
            "status": "SUCCESS",
            "message": "Payment completed.",
            "transactionId": (
                "ELEC-TXN-" + uuid4().hex[:12].upper()
            ),
            "clientReference": client_reference,
            "accountNumber": account,
            "amount": amount
        }

    PAYMENT_RECORDS[client_reference] = record

    if account in {
        "TIMEOUT",
        "TIMEOUT_FAIL",
        "TIMEOUT_PENDING"
    }:
        await asyncio.sleep(12)

    return JSONResponse(
        status_code=(
            400 if record["status"] == "FAILED" else 200
        ),
        content=record
    )


@app.post("/v2/payments/status")
async def payment_status(request: Request):

    payload = await request.json()

    await verify_signature(request, payload)

    client_reference = payload.get("clientReference")

    if (
        not isinstance(client_reference, str)
        or not client_reference.strip()
    ):
        raise HTTPException(
            status_code=400,
            detail="Client reference is required."
        )

    record = PAYMENT_RECORDS.get(client_reference)

    if record is None:
        return {
            "status": "UNKNOWN",
            "message": "Payment reference was not found.",
            "clientReference": client_reference
        }

    return {
        "status": record["status"],
        "message": record["message"],
        "clientReference": client_reference,
        "transactionId": record.get("transactionId")
    }