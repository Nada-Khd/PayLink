import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

import httpx

from app.billers.biller_adapter import BillerAdapter, BillerResponse


class AquaCoAdapter(BillerAdapter):
    BILLER_CODE = "AQUACO"

    @classmethod
    def from_biller_config(cls, biller):
        return cls(
            base_url=biller["base_url"],
            timeout=biller["timeout_seconds"]
        )


    def __init__(self, base_url, timeout=5):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _build_request(
        self,
        operation,
        account_number=None,
        amount=None,
        client_reference=None
    ):
        envelope = ET.Element("Envelope")
        body = ET.SubElement(envelope, "Body")

        request = ET.SubElement(body, operation)

        if account_number is not None:
            ET.SubElement(
                request,
                "AccountNumber"
            ).text = str(account_number)

        if amount is not None:
            ET.SubElement(
                request,
                "Amount"
            ).text = str(amount)

        if client_reference is not None:
            ET.SubElement(
                request,
                "ClientReference"
            ).text = str(client_reference)

        return ET.tostring(
            envelope,
            encoding="unicode"
        )

    def _parse_response(self, response_text):
        root = ET.fromstring(response_text)

        def get_value(tag):
            element = root.find(f".//{tag}")

            if element is None or element.text is None:
                return None

            return element.text.strip()

        status = (get_value("Status") or "").upper()
        message = get_value("Message") or "No message returned."
        transaction_id = get_value("TransactionId")
        bill_amount = get_value("BillAmount")
        client_reference = get_value("ClientReference")

        amount = None

        if bill_amount:
            amount = Decimal(bill_amount)

        return BillerResponse(
            status=status,
            message=message,
            external_reference=transaction_id,
            amount=amount,
            raw_response={
                "status": status,
                "message": message,
                "transaction_id": transaction_id,
                "bill_amount": bill_amount,
                "client_reference": client_reference
            }
        )

    def inquire(self, account_number, **kwargs):
        xml_request = self._build_request(
            "WaterInquiry",
            account_number
        )

        try:
            response = httpx.post(
                f"{self.base_url}/soap",
                content=xml_request,
                headers={"Content-Type": "text/xml"},
                timeout=self.timeout
            )

            response.raise_for_status()

            result = self._parse_response(response.text)

            if result.status != "SUCCESS":
                result.status = "FAILED"

            return result

        except httpx.TimeoutException:
            return BillerResponse(
                status="FAILED",
                message="AquaCo inquiry timed out."
            )

        except (
            httpx.HTTPError,
            ET.ParseError,
            InvalidOperation,
            ValueError
        ) as error:
            return BillerResponse(
                status="FAILED",
                message=f"AquaCo inquiry error: {error}"
            )

    def pay(
        self,
        account_number,
        amount,
        client_reference,
        **kwargs
    ):
        try:
            amount = Decimal(str(amount))

            if not amount.is_finite() or amount <= 0:
                raise ValueError(
                    "Amount must be greater than zero."
                )

            if amount != amount.quantize(Decimal("0.01")):
                raise ValueError(
                    "Amount cannot have more than two decimal places."
                )

        except (
            InvalidOperation,
            ValueError,
            TypeError
        ) as error:
            return BillerResponse(
                status="FAILED",
                message=str(error)
            )

        xml_request = self._build_request(
            "WaterPayment",
            account_number,
            amount,
            client_reference
        )

        try:
            response = httpx.post(
                f"{self.base_url}/soap",
                content=xml_request,
                headers={"Content-Type": "text/xml"},
                timeout=self.timeout
            )

            if 400 <= response.status_code < 500:
                return BillerResponse(
                    status="FAILED",
                    message=f"AquaCo rejected the request: {response.text}"
                )

            if response.status_code >= 500:
                return BillerResponse(
                    status="UNKNOWN",
                    message="AquaCo server error. Payment outcome is uncertain."
                )

            response.raise_for_status()

            result = self._parse_response(response.text)

            if result.status == "SUCCESS":
                return result

            if result.status in ("FAILED", "REJECTED"):
                result.status = "FAILED"
                return result

            result.status = "UNKNOWN"
            return result

        except (httpx.TimeoutException, httpx.NetworkError):
            return BillerResponse(
                status="UNKNOWN",
                message="AquaCo payment timed out or the connection was lost."
            )

        except (
            httpx.HTTPError,
            ET.ParseError,
            InvalidOperation,
            ValueError
        ) as error:
            return BillerResponse(
                status="UNKNOWN",
                message=f"AquaCo payment outcome is uncertain: {error}"
            )

    def query_status(self, client_reference, **kwargs):

        if (
            not isinstance(client_reference, str)
            or not client_reference.strip()
        ):
            return BillerResponse(
                status="UNKNOWN",
                message="A valid payment reference is required."
            )

        xml_request = self._build_request(
            "WaterPaymentStatus",
            client_reference=client_reference
        )

        try:
            response = httpx.post(
                f"{self.base_url}/soap",
                content=xml_request,
                headers={"Content-Type": "text/xml"},
                timeout=self.timeout
            )

            response.raise_for_status()

            result = self._parse_response(response.text)

            if (
                result.raw_response["client_reference"]
                != client_reference
            ):
                return BillerResponse(
                    status="UNKNOWN",
                    message="AquaCo returned a different reference."
                )

            if result.status == "SUCCESS":
                return result

            if result.status in {"FAILED", "REJECTED"}:
                result.status = "FAILED"
                return result

            result.status = "UNKNOWN"
            return result

        except httpx.TimeoutException:
            return BillerResponse(
                status="UNKNOWN",
                message="AquaCo status query timed out."
            )

        except (
            httpx.HTTPError,
            ET.ParseError,
            InvalidOperation,
            ValueError
        ):
            return BillerResponse(
                status="UNKNOWN",
                message="AquaCo status could not be confirmed."
            )