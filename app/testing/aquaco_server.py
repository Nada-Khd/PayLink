import asyncio
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from fastapi import FastAPI, Request
from fastapi.responses import Response

app = FastAPI(title="AquaCo Mock SOAP Server")

BILL_AMOUNT = Decimal("1000.00")

PAYMENT_RECORDS = {}


def make_soap_response(
    status,
    message,
    transaction_id=None,
    bill_amount=None,
    client_reference=None
):
    envelope = ET.Element("Envelope")
    body = ET.SubElement(envelope, "Body")
    result = ET.SubElement(body, "Response")

    ET.SubElement(result, "Status").text = status
    ET.SubElement(result, "Message").text = message

    if transaction_id:
        ET.SubElement(
            result,
            "TransactionId"
        ).text = transaction_id

    if bill_amount is not None:
        ET.SubElement(
            result,
            "BillAmount"
        ).text = str(bill_amount)

    if client_reference is not None:
        ET.SubElement(
            result,
            "ClientReference"
        ).text = client_reference

    return ET.tostring(
        envelope,
        encoding="unicode"
    )


def soap_response(status, message, **kwargs):

    return Response(
        content=make_soap_response(
            status,
            message,
            **kwargs
        ),
        media_type="text/xml"
    )


def get_value(operation, tag):

    element = operation.find(tag)

    if element is None or element.text is None:
        return None

    return element.text.strip()


def record_response(record):

    return soap_response(
        record["status"],
        record["message"],
        transaction_id=record.get("transaction_id"),
        bill_amount=record.get("amount"),
        client_reference=record["client_reference"]
    )


@app.get("/")
def home():
    return {
        "message": "AquaCo mock SOAP server is running."
    }


@app.post("/soap")
async def soap_endpoint(request: Request):

    try:
        xml_text = (await request.body()).decode("utf-8")
        root = ET.fromstring(xml_text)

        operation = None

        for element in root.iter():
            if element.tag in (
                "WaterInquiry",
                "WaterPayment",
                "WaterPaymentStatus"
            ):
                operation = element
                break

        if operation is None:
            return soap_response(
                "FAILED",
                "Unknown SOAP operation."
            )

        client_reference = get_value(
            operation,
            "ClientReference"
        )

        if operation.tag == "WaterPaymentStatus":

            if not client_reference:
                return soap_response(
                    "UNKNOWN",
                    "Client reference is required."
                )

            record = PAYMENT_RECORDS.get(
                client_reference
            )

            if record is None:
                return soap_response(
                    "UNKNOWN",
                    "Payment reference was not found.",
                    client_reference=client_reference
                )

            return record_response(record)

        account_number = get_value(
            operation,
            "AccountNumber"
        )

        if not account_number:
            return soap_response(
                "FAILED",
                "Account number is required."
            )

        if operation.tag == "WaterInquiry":

            if account_number == "TIMEOUT":
                await asyncio.sleep(12)

            if account_number == "FAIL":
                return soap_response(
                    "FAILED",
                    "Account was not found."
                )

            return soap_response(
                "SUCCESS",
                "Inquiry successful.",
                bill_amount=BILL_AMOUNT
            )

        if not client_reference:
            return soap_response(
                "FAILED",
                "Client reference is required."
            )

        amount_text = get_value(operation, "Amount")

        if not amount_text:
            return soap_response(
                "FAILED",
                "Amount is required."
            )

        try:
            amount = Decimal(amount_text)

        except InvalidOperation:
            return soap_response(
                "FAILED",
                "Invalid amount."
            )

        if (
            not amount.is_finite()
            or amount <= 0
            or amount > BILL_AMOUNT
        ):
            return soap_response(
                "FAILED",
                "Invalid amount or amount exceeds bill."
            )

        existing = PAYMENT_RECORDS.get(
            client_reference
        )

        if existing is not None:

            if (
                existing["account_number"] != account_number
                or existing["amount"] != amount
            ):
                return soap_response(
                    "UNKNOWN",
                    "Conflicting payment reference.",
                    client_reference=client_reference
                )

            return record_response(existing)

        record = {
            "client_reference": client_reference,
            "account_number": account_number,
            "amount": amount,
            "transaction_id": None
        }

        if account_number in {"FAIL", "TIMEOUT_FAIL"}:

            record["status"] = "FAILED"
            record["message"] = "Account was not found."

        elif account_number == "TIMEOUT_PENDING":

            record["status"] = "PENDING"
            record["message"] = "Payment is still processing."

        else:

            record["status"] = "SUCCESS"
            record["message"] = "Payment completed."
            record["transaction_id"] = "AQUA-TXN-001"

        PAYMENT_RECORDS[client_reference] = record

        if account_number in {
            "TIMEOUT",
            "TIMEOUT_FAIL",
            "TIMEOUT_PENDING"
        }:
            await asyncio.sleep(12)

        return record_response(record)

    except (ET.ParseError, UnicodeDecodeError):
        return soap_response(
            "FAILED",
            "Invalid XML request."
        )