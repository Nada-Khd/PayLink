import asyncio
import os
from decimal import Decimal, InvalidOperation
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException

app = FastAPI(title="TopUpNet Mock Server")

CALLBACK_DELAY = 5

SEND_DUPLICATE_CALLBACK = (
    os.getenv("TOPUPNET_DUPLICATE_CALLBACK", "no").lower()
    == "yes"
)

PAYMENT_RECORDS = {}

BACKGROUND_TASKS = set()


async def send_callback(
    callback_url,
    external_reference,
    client_reference,
    status
):
    payload = {
        "externalReference": external_reference,
        "clientReference": client_reference,
        "status": status
    }

    secret = os.getenv("TOPUPNET_CALLBACK_SECRET", "")
    if not secret:
        raise RuntimeError("Callback authentication is not configured.")
    allowed_url = os.getenv("TOPUPNET_CALLBACK_URL", "http://api:8000/callbacks/topupnet")
    if callback_url != allowed_url:
        raise ValueError("Unapproved callback destination.")
    headers = {"X-TopUpNet-Secret": secret}
    try:
        async with httpx.AsyncClient(timeout=10) as client:

            await client.post(
                callback_url,
                json=payload,
                headers=headers
            )

            if SEND_DUPLICATE_CALLBACK:
                await client.post(
                    callback_url,
                    json=payload,
                    headers=headers
                )

    except httpx.HTTPError as error:
        print("Callback delivery failed:", error)


async def complete_topup(
    client_reference,
    final_status,
    deliver_callback
):
    await asyncio.sleep(CALLBACK_DELAY)

    record = PAYMENT_RECORDS[client_reference]

    record["status"] = final_status

    if final_status == "SUCCESS":
        record["message"] = "Top-up completed."
    else:
        record["message"] = "Top-up failed."

    if deliver_callback:

        await send_callback(
            callback_url=record["callback_url"],
            external_reference=record["externalReference"],
            client_reference=client_reference,
            status=final_status
        )


@app.get("/")
def home():
    return {
        "message": "TopUpNet mock server is running."
    }


@app.post("/v1/topups")
async def create_topup(payload: dict):

    phone_number = payload.get("phoneNumber")
    amount = payload.get("amount")
    client_reference = payload.get("clientReference")
    callback_url = payload.get("callbackUrl")

    if not all([
        phone_number,
        amount,
        client_reference,
        callback_url
    ]):
        raise HTTPException(
            status_code=400,
            detail="Missing top-up information."
        )

    if not all(
        isinstance(value, str) and value.strip()
        for value in (
            phone_number,
            client_reference,
            callback_url
        )
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid top-up information."
        )

    try:
        amount_value = Decimal(str(amount))

        if (
            not amount_value.is_finite()
            or amount_value <= 0
        ):
            raise ValueError()

    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Invalid amount."
        ) from None

    existing = PAYMENT_RECORDS.get(client_reference)

    if existing is not None:

        if (
            existing["phone_number"] != phone_number
            or existing["amount"] != amount_value
            or existing["callback_url"] != callback_url
        ):
            raise HTTPException(
                status_code=409,
                detail="Conflicting payment reference."
            )

        if existing["status"] == "FAILED":
            raise HTTPException(
                status_code=400,
                detail="Top-up rejected or failed."
            )

        return {
            "status": "ACCEPTED",
            "message": "Top-up was already registered.",
            "externalReference": existing["externalReference"],
            "clientReference": client_reference
        }

    external_reference = (
        "TOPUP-" + uuid4().hex[:12].upper()
    )

    record = {
        "status": "PENDING",
        "message": "Top-up request accepted.",
        "externalReference": external_reference,
        "clientReference": client_reference,
        "phone_number": phone_number,
        "amount": amount_value,
        "callback_url": callback_url
    }

    PAYMENT_RECORDS[client_reference] = record

    if phone_number == "FAIL":

        record["status"] = "FAILED"
        record["message"] = "Top-up rejected."

        raise HTTPException(
            status_code=400,
            detail="Top-up rejected."
        )

    if phone_number != "STAY_PENDING":

        final_status = (
            "FAILED"
            if phone_number in {
                "ASYNC_FAIL",
                "NO_CALLBACK_FAIL",
                "TIMEOUT_FAIL"
            }
            else "SUCCESS"
        )

        deliver_callback = phone_number not in {
            "NO_CALLBACK",
            "NO_CALLBACK_FAIL",
            "TIMEOUT",
            "TIMEOUT_FAIL"
        }

        task = asyncio.create_task(
            complete_topup(
                client_reference=client_reference,
                final_status=final_status,
                deliver_callback=deliver_callback
            )
        )

        BACKGROUND_TASKS.add(task)

        task.add_done_callback(
            BACKGROUND_TASKS.discard
        )

    if phone_number in {
        "TIMEOUT",
        "TIMEOUT_FAIL"
    }:
        await asyncio.sleep(12)

    return {
        "status": "ACCEPTED",
        "message": "Top-up request accepted.",
        "externalReference": external_reference,
        "clientReference": client_reference
    }


@app.get("/v1/topups/status")
async def topup_status(clientReference: str):

    record = PAYMENT_RECORDS.get(clientReference)

    if record is None:

        return {
            "status": "UNKNOWN",
            "message": "Top-up reference was not found.",
            "clientReference": clientReference
        }

    return {
        "status": record["status"],
        "message": record["message"],
        "externalReference": record["externalReference"],
        "clientReference": record["clientReference"]
    }
