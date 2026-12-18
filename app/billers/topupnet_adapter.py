from decimal import Decimal, InvalidOperation

import httpx

from app.billers.biller_adapter import BillerAdapter, BillerResponse


class TopUpNetAdapter(BillerAdapter):
    BILLER_CODE = "TOPUPNET"

    @classmethod
    def from_biller_config(cls, biller):
        import os
        callback_url = os.getenv(
            "TOPUPNET_CALLBACK_URL",
            "http://127.0.0.1:8000/callbacks/topupnet"
        )
        return cls(
            base_url=biller["base_url"],
            callback_url=callback_url,
            timeout=biller["timeout_seconds"]
        )


    def __init__(self, base_url, callback_url, timeout=5):
        self.base_url = base_url.rstrip("/")
        self.callback_url = callback_url
        self.timeout = timeout

    def inquire(self, account_number, **kwargs):
        return BillerResponse(
            status="FAILED",
            message="TopUpNet does not support live inquiries."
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
                raise ValueError("Amount must be greater than zero.")

            if amount != amount.quantize(Decimal("0.01")):
                raise ValueError(
                    "Amount cannot have more than two decimal places."
                )

        except (InvalidOperation, ValueError, TypeError) as error:
            return BillerResponse(
                status="FAILED",
                message=str(error)
            )

        payload = {
            "phoneNumber": account_number,
            "amount": str(amount),
            "clientReference": client_reference,
            "callbackUrl": self.callback_url
        }

        try:
            response = httpx.post(
                f"{self.base_url}/v1/topups",
                json=payload,
                timeout=self.timeout
            )

            if 400 <= response.status_code < 500:
                return BillerResponse(
                    status="FAILED",
                    message=f"TopUpNet rejected the request: {response.text}"
                )

            if response.status_code >= 500:
                return BillerResponse(
                    status="UNKNOWN",
                    message="TopUpNet server error. Payment outcome is uncertain."
                )

            response.raise_for_status()
            data = response.json()

            status = str(data.get("status", "")).upper()

            if status in ("ACCEPTED", "PENDING"):
                return BillerResponse(
                    status="PENDING",
                    message=data.get(
                        "message",
                        "Top-up accepted. Waiting for callback."
                    ),
                    external_reference=data.get("externalReference"),
                    amount=amount,
                    raw_response=data
                )

            if status in ("FAILED", "REJECTED"):
                return BillerResponse(
                    status="FAILED",
                    message=data.get("message", "Top-up rejected."),
                    raw_response=data
                )

            return BillerResponse(
                status="UNKNOWN",
                message="TopUpNet returned an unknown status.",
                raw_response=data
            )

        except (httpx.TimeoutException, httpx.NetworkError):
            return BillerResponse(
                status="UNKNOWN",
                message="TopUpNet response was not received. Await status confirmation."
            )

        except (httpx.HTTPError, ValueError) as error:
            return BillerResponse(
                status="UNKNOWN",
                message=f"TopUpNet payment outcome is uncertain: {error}"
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

        try:
            response = httpx.get(
                f"{self.base_url}/v1/topups/status",
                params={
                    "clientReference": client_reference
                },
                timeout=self.timeout
            )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):
                return BillerResponse(
                    status="UNKNOWN",
                    message="Invalid TopUpNet status response."
                )

            if data.get("clientReference") != client_reference:
                return BillerResponse(
                    status="UNKNOWN",
                    message="TopUpNet returned a different reference."
                )

            status = str(
                data.get("status", "")
            ).strip().upper()

            if status in {"SUCCESS", "COMPLETED"}:
                return BillerResponse(
                    status="SUCCESS",
                    message="TopUpNet confirmed payment success.",
                    external_reference=data.get("externalReference"),
                    raw_response=data
                )

            if status in {"FAILED", "REJECTED"}:
                return BillerResponse(
                    status="FAILED",
                    message="TopUpNet confirmed payment failure.",
                    external_reference=data.get("externalReference"),
                    raw_response=data
                )

            return BillerResponse(
                status="UNKNOWN",
                message="TopUpNet payment remains unresolved.",
                raw_response=data
            )

        except httpx.TimeoutException:
            return BillerResponse(
                status="UNKNOWN",
                message="TopUpNet status query timed out."
            )

        except (httpx.HTTPError, ValueError):
            return BillerResponse(
                status="UNKNOWN",
                message="TopUpNet status could not be confirmed."
            )