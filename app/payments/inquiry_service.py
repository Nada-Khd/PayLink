from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from app.fees import calculate_fee

from app.billers import biller_repository
from app.billers.factory import create_biller_adapter
from app.payments.inquiry_repository import (
    create_inquiry,
    get_inquiry_by_id,
)


def _validate_inputs(service_id, input_values):
    """Validate customer inputs against the service configuration."""

    if not isinstance(input_values, dict):
        raise TypeError("Input values must be a dictionary.")

    fields = biller_repository.get_service_input_fields(service_id)

    if not fields:
        raise ValueError("No input fields are configured for this service.")

    normalized = {}
    unknown = set(input_values) - {field["field_name"] for field in fields}
    if unknown:
        raise ValueError("Unexpected input field(s): " + ", ".join(sorted(unknown)))
    for field in fields:
        name = field["field_name"]
        value = input_values.get(name)
        if value is None or not str(value).strip():
            if field["is_required"]:
                raise ValueError(f"{field['label']} is required.")
            continue
        value = str(value).strip()
        data_type = field["data_type"]
        if data_type == "NUMBER":
            try:
                number = Decimal(value)
                if not number.is_finite() or number <= 0:
                    raise ValueError()
            except (InvalidOperation, ValueError) as error:
                raise ValueError(f"{field['label']} must be a positive number.") from error
        elif data_type == "PHONE" and (not value.isascii() or not value.isdigit() or not 10 <= len(value) <= 13):
            raise ValueError(f"{field['label']} must be a valid phone number.")
        elif data_type == "EMAIL" and ("@" not in value or "." not in value.split("@")[-1]):
            raise ValueError(f"{field['label']} must be a valid email.")
        normalized[name] = value
    return normalized


def create_bill_inquiry(customer_id, service_id, input_values):
    """Create a bill inquiry using the configured biller adapter."""

    if not isinstance(customer_id, int) or customer_id <= 0:
        raise ValueError("A valid customer ID is required.")

    if not isinstance(service_id, int) or service_id <= 0:
        raise ValueError("A valid service ID is required.")

    service = biller_repository.get_service_for_inquiry(service_id)

    if service is None:
        raise ValueError("Service does not exist.")

    if not service["service_is_active"]:
        raise ValueError("This service is currently disabled.")

    if not service["biller_is_active"]:
        raise ValueError("This biller is currently disabled.")

    if not service["fee_rule_id"] or not service["fee_rule_name"]:
        raise ValueError("No fee rule is configured for this service.")

    input_values = _validate_inputs(service_id, input_values)

    customer = biller_repository.get_customer_user(customer_id)
    if customer is None or customer["role"] != "CUSTOMER" or customer["status"] != "ACTIVE":
        raise ValueError("An active customer account is required.")
    now = datetime.now(UTC).replace(tzinfo=None)
    if customer.get("blocked_until") and customer["blocked_until"] > now:
        raise ValueError("This customer account is temporarily blocked.")

    account = next((input_values[key] for key in (
        "account_number", "meter_number", "phone_number", "phone", "account", "meter"
    ) if input_values.get(key)), None)
    if not account:
        raise ValueError("An account, meter or phone number is required.")

    if service["biller_code"] == "TOPUPNET":
        raw_amount = input_values.get("amount")
    else:
        adapter = create_biller_adapter(service["biller_code"])
        response = adapter.inquire(account)
        if response.status != "SUCCESS":
            inquiry_id = create_inquiry(customer_id, service_id, input_values,
                                        Decimal("0.00"), Decimal("0.00"), status="FAILED")
            return get_inquiry_by_id(inquiry_id)
        raw_amount = response.amount
    try:
        amount_due = Decimal(str(raw_amount))
        if not amount_due.is_finite() or amount_due <= 0 or amount_due != amount_due.quantize(Decimal("0.01")):
            raise ValueError("Invalid inquiry amount.")
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("Invalid inquiry amount.") from error

    if not (
        Decimal(str(service["min_amount"]))
        <= amount_due
        <= Decimal(str(service["max_amount"]))
    ):
        raise ValueError("The bill amount is outside the allowed range.")

    fee = calculate_fee(service["fee_rule_name"], amount_due)

    inquiry_id = create_inquiry(
        customer_id=customer_id,
        service_id=service_id,
        input_values=input_values,
        amount_due=amount_due,
        fee=fee
    )

    return get_inquiry_by_id(inquiry_id)
