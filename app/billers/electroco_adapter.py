import hashlib
import hmac
import json
from decimal import Decimal, InvalidOperation

import httpx

from app.billers.biller_adapter import BillerAdapter, BillerResponse


class ElectroCoAdapter(BillerAdapter):
    BILLER_CODE = "ELECTROCO"

    @classmethod
    def from_biller_config(cls, biller):
        import os
        secret = os.getenv("ELECTROCO_SIGNING_SECRET")
        if not secret:
            raise ValueError("ELECTROCO_SIGNING_SECRET is missing from the environment.")
        return cls(
            base_url=biller["base_url"],
            signing_secret=secret,
            timeout=biller["timeout_seconds"]
        )


    def __init__(self, base_url, signing_secret, timeout=5):
        self.base_url = base_url.rstrip("/")
        self.signing_secret = signing_secret
        self.timeout = timeout

    def _convert_to_piasters(self, amount):
        amount = Decimal(str(amount))

        if not amount.is_finite() or amount <= 0:
            raise ValueError("Amount must be greater than zero.")

        piasters = amount * 100

        if piasters != piasters.to_integral_value():
            raise ValueError(
                "Amount cannot have more than two decimal places."
            )

        return int(piasters)

    def _create_signature(self, payload):
        body = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":")
        )

        signature = hmac.new(
            self.signing_secret.encode("utf-8"),
            body.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

        return signature

    def _headers(self, payload):
        return {
            "Content-Type": "application/json",
            "X-Signature": self._create_signature(payload)
        }

    def inquire(self, account_number, **kwargs):
        payload = {
            "accountNumber": account_number
        }

        try:
            response = httpx.post(
                f"{self.base_url}/v2/inquiries",
                json=payload,
                headers=self._headers(payload),
                timeout=self.timeout
            )

            response.raise_for_status()
            data = response.json()

            status = str(data.get("status", "")).upper()

            if status == "SUCCESS":
                return BillerResponse(
                    status="SUCCESS",
                    message=data.get(
                        "message", "Inquiry successful."
                    ),
                    external_reference=data.get("reference"),
                    amount=(
                        Decimal(str(data["billAmountPiasters"]))
                        / Decimal(100)
                    ),
                    raw_response=data
                )

            return BillerResponse(
                status="FAILED",
                message=data.get("message", "Inquiry failed."),
                raw_response=data
            )

        except httpx.TimeoutException:
            return BillerResponse(
                status="FAILED",
                message="ElectroCo inquiry timed out."
            )

        except (httpx.HTTPError, ValueError, KeyError) as error:
            return BillerResponse(
                status="FAILED",
                message=f"ElectroCo inquiry error: {error}"
            )

    def pay(
        self,
        account_number,
        amount,
        client_reference,
        **kwargs
    ):
        try:
            piasters = self._convert_to_piasters(amount)

            payload = {
                "accountNumber": account_number,
                "amount": piasters,
                "clientReference": client_reference
            }

        except (ValueError, TypeError, InvalidOperation) as error:
            return BillerResponse(
                status="FAILED",
                message=str(error)
            )

        try:
            response = httpx.post(
                f"{self.base_url}/v2/payments",
                json=payload,
                headers=self._headers(payload),
                timeout=self.timeout
            )

            if 400 <= response.status_code < 500:
                return BillerResponse(
                    status="FAILED",
                    message=(
                        "ElectroCo rejected the payment: "
                        f"{response.text}"
                    )
                )

            if response.status_code >= 500:
                return BillerResponse(
                    status="UNKNOWN",
                    message=(
                        "ElectroCo server error. "
                        "Payment outcome is uncertain."
                    )
                )

            response.raise_for_status()
            data = response.json()

            status = str(data.get("status", "")).upper()

            if status == "SUCCESS":
                return BillerResponse(
                    status="SUCCESS",
                    message=data.get(
                        "message", "Payment successful."
                    ),
                    external_reference=data.get("transactionId"),
                    amount=Decimal(str(amount)),
                    raw_response=data
                )

            if status in ("FAILED", "REJECTED"):
                return BillerResponse(
                    status="FAILED",
                    message=data.get(
                        "message", "Payment rejected."
                    ),
                    raw_response=data
                )

            return BillerResponse(
                status="UNKNOWN",
                message=(
                    "ElectroCo returned an "
                    "unrecognized payment status."
                ),
                raw_response=data
            )

        except (httpx.TimeoutException, httpx.NetworkError):
            return BillerResponse(
                status="UNKNOWN",
                message=(
                    "ElectroCo payment timed out "
                    "or the connection was lost."
                )
            )

        except (httpx.HTTPError, ValueError) as error:
            return BillerResponse(
                status="UNKNOWN",
                message=(
                    "ElectroCo payment outcome is uncertain: "
                    f"{error}"
                )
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

        payload = {
            "clientReference": client_reference
        }

        try:
            response = httpx.post(
                f"{self.base_url}/v2/payments/status",
                json=payload,
                headers=self._headers(payload),
                timeout=self.timeout
            )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):
                return BillerResponse(
                    status="UNKNOWN",
                    message="Invalid ElectroCo status response."
                )

            if data.get("clientReference") != client_reference:
                return BillerResponse(
                    status="UNKNOWN",
                    message="ElectroCo returned a different reference."
                )

            status = str(
                data.get("status", "")
            ).strip().upper()

            if status == "SUCCESS":
                return BillerResponse(
                    status="SUCCESS",
                    message="ElectroCo confirmed payment success.",
                    external_reference=data.get("transactionId"),
                    raw_response=data
                )

            if status in {"FAILED", "REJECTED"}:
                return BillerResponse(
                    status="FAILED",
                    message="ElectroCo confirmed payment failure.",
                    raw_response=data
                )

            return BillerResponse(
                status="UNKNOWN",
                message="ElectroCo payment remains unresolved.",
                raw_response=data
            )

        except httpx.TimeoutException:
            return BillerResponse(
                status="UNKNOWN",
                message="ElectroCo status query timed out."
            )

        except (httpx.HTTPError, ValueError):
            return BillerResponse(
                status="UNKNOWN",
                message="ElectroCo status could not be confirmed."
            )