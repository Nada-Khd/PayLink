from decimal import Decimal, InvalidOperation

from app.billers import biller_repository

ALLOWED_PROTOCOLS = {
    "REST_JSON",
    "SOAP_XML",
    "ASYNC_JSON",
    "BATCH_FILE"
}


def add_biller(
    code,
    name,
    protocol,
    base_url,
    timeout_seconds=5
):
    code = str(code).strip().upper()
    name = str(name).strip()
    protocol = str(protocol).strip().upper()
    base_url = str(base_url).strip()

    if not code or not name or not base_url:
        raise ValueError("Code, name, and base URL are required.")

    if protocol not in ALLOWED_PROTOCOLS:
        raise ValueError("Unsupported biller protocol.")

    if not isinstance(timeout_seconds, int) or timeout_seconds <= 0:
        raise ValueError("Timeout must be a positive integer.")

    existing = biller_repository.get_biller_by_code(code)

    if existing is not None:
        raise ValueError("A biller with this code already exists.")

    return biller_repository.add_biller(
        code=code,
        name=name,
        protocol=protocol,
        base_url=base_url,
        timeout_seconds=timeout_seconds
    )


def get_all_billers():
    return biller_repository.get_all_billers()


def get_biller_by_code(code):
    return biller_repository.get_biller_by_code(
        str(code).strip().upper()
    )


def update_biller(
    biller_id,
    name=None,
    base_url=None,
    timeout_seconds=None
):
    if name is not None and not str(name).strip():
        raise ValueError("Biller name cannot be empty.")

    if base_url is not None and not str(base_url).strip():
        raise ValueError("Base URL cannot be empty.")

    if timeout_seconds is not None and (
        not isinstance(timeout_seconds, int) or timeout_seconds <= 0
    ):
        raise ValueError("Timeout must be a positive integer.")
    return biller_repository.update_biller(
        biller_id=biller_id,
        name=name.strip() if name is not None else None,
        base_url=base_url.strip() if base_url is not None else None,
        timeout_seconds=timeout_seconds
    )


def disable_biller(biller_id):
    return biller_repository.disable_biller(biller_id)


def add_biller_service(
    biller_id,
    code,
    name,
    min_amount,
    max_amount,
    fee_rule_id=None
):
    code = str(code).strip().upper()
    name = str(name).strip()

    if not code or not name:
        raise ValueError("Service code and name are required.")

    try:
        minimum = Decimal(str(min_amount))
        maximum = Decimal(str(max_amount))

        if not minimum.is_finite() or not maximum.is_finite():
            raise ValueError("Service amounts must be valid numbers.")

    except (InvalidOperation, TypeError):
        raise ValueError("Invalid service amount.")

    if minimum < 0:
        raise ValueError("Minimum amount cannot be negative.")

    if maximum <= 0 or maximum < minimum:
        raise ValueError("Maximum amount must be greater than minimum amount.")

    biller = biller_repository.get_biller_by_code_for_id(biller_id)

    if biller is None:
        raise ValueError("Biller does not exist.")

    return biller_repository.add_biller_service(
        biller_id=biller_id,
        code=code,
        name=name,
        min_amount=minimum,
        max_amount=maximum,
        fee_rule_id=fee_rule_id
    )


def get_biller_services(biller_id):
    return biller_repository.get_biller_services(biller_id)


def add_service_input_field(
    service_id,
    field_name,
    label,
    data_type="TEXT",
    is_required=True
):
    field_name = str(field_name).strip()
    label = str(label).strip()
    data_type = str(data_type).strip().upper()

    if not field_name or not label:
        raise ValueError("Field name and label are required.")

    if data_type not in ("TEXT", "NUMBER", "PHONE", "EMAIL"):
        raise ValueError("Unsupported input field data type.")

    return biller_repository.add_service_input_field(
        service_id=service_id,
        field_name=field_name,
        label=label,
        data_type=data_type,
        is_required=bool(is_required)
    )


def get_service_input_fields(service_id):
    return biller_repository.get_service_input_fields(service_id)



def update_biller_service(
    service_id, code=None, name=None,
    min_amount=None, max_amount=None, fee_rule_id=None
):
    if code is not None:
        code = str(code).strip().upper()
        if not code:
            raise ValueError("Service code cannot be empty.")
    if name is not None:
        name = str(name).strip()
        if not name:
            raise ValueError("Service name cannot be empty.")
    if min_amount is not None:
        min_amount = Decimal(str(min_amount))
    if max_amount is not None:
        max_amount = Decimal(str(max_amount))
    if min_amount is not None and min_amount < 0:
        raise ValueError("Minimum amount cannot be negative.")
    if max_amount is not None and max_amount <= 0:
        raise ValueError("Maximum amount must be positive.")
    existing = biller_repository.get_service_with_biller(service_id)
    if existing is None:
        raise ValueError("Service not found.")
    minimum = min_amount if min_amount is not None else Decimal(str(existing["min_amount"]))
    maximum = max_amount if max_amount is not None else Decimal(str(existing["max_amount"]))
    if maximum < minimum:
        raise ValueError("Maximum amount must be greater than or equal to minimum.")
    return biller_repository.update_biller_service(
        service_id, code, name, minimum if min_amount is not None else None,
        maximum if max_amount is not None else None, fee_rule_id
    )


def disable_biller_service(service_id):
    if biller_repository.get_service_with_biller(service_id) is None:
        raise ValueError("Service not found.")
    return biller_repository.disable_biller_service(service_id)


def get_customer_catalog():
    """Return active billers/services and their required customer input fields."""
    catalog = []
    for service in biller_repository.get_service_catalog():
        if not service["biller_is_active"] or not service["service_is_active"]:
            continue
        fields = biller_repository.get_service_input_fields(
            service["service_id"]
        )
        catalog.append({
            "service_id": service["service_id"],
            "service_code": service["service_code"],
            "service_name": service["service_name"],
            "min_amount": service["min_amount"],
            "max_amount": service["max_amount"],
            "biller_code": service["biller_code"],
            "biller_name": service["biller_name"],
            "protocol": service["protocol"],
            "input_fields": fields
        })
    return catalog
