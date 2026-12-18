
from decimal import Decimal
from uuid import uuid4

import httpx

from app.billers import biller_service as catalog
from app.billers.factory import create_biller_adapter


def expect_error(function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except ValueError as error:
        print("PASS: Rejected invalid operation:", error)
    else:
        raise AssertionError("Expected ValueError")


print("\n===== 1. CONNECTIVITY CHECK =====")

for host in ("electroco", "aquaco", "topupnet"):
    response = httpx.get(
        f"http://{host}:8000/openapi.json",
        timeout=10,
    )
    response.raise_for_status()
    print("PASS:", host)


print("\n===== 2. REGISTER BILLERS =====")

configurations = [
    {
        "code": "ELECTROCO",
        "name": "ElectroCo",
        "protocol": "REST_JSON",
        "base_url": "http://electroco:8000",
        "timeout_seconds": 10,
    },
    {
        "code": "AQUACO",
        "name": "AquaCo",
        "protocol": "SOAP_XML",
        "base_url": "http://aquaco:8000",
        "timeout_seconds": 10,
    },
    {
        "code": "TOPUPNET",
        "name": "TopUpNet",
        "protocol": "ASYNC_JSON",
        "base_url": "http://topupnet:8000",
        "timeout_seconds": 10,
    },
]

for config in configurations:
    existing = catalog.get_biller_by_code(config["code"])

    if existing is None:
        biller_id = catalog.add_biller(**config)
        print("Created:", config["code"], biller_id)
    else:
        catalog.update_biller(
            biller_id=existing["id"],
            name=config["name"],
            base_url=config["base_url"],
            timeout_seconds=config["timeout_seconds"],
        )
        print("Updated:", config["code"])

    biller = catalog.get_biller_by_code(config["code"])

    assert biller["protocol"] == config["protocol"]
    assert biller["base_url"] == config["base_url"]
    assert biller["timeout_seconds"] == 10
    assert biller["is_active"]

    print("PASS:", config["code"])


print("\n===== 3. REGISTER SERVICES =====")

services = [
    (
        "ELECTROCO",
        "ELECTRICITY",
        "Electricity Payment",
        "account_number",
        "Account Number",
        "TEXT",
    ),
    (
        "AQUACO",
        "WATER",
        "Water Payment",
        "account_number",
        "Water Account Number",
        "TEXT",
    ),
    (
        "TOPUPNET",
        "MOBILE_TOPUP",
        "Mobile Top-up",
        "phone_number",
        "Mobile Phone Number",
        "PHONE",
    ),
]

for (
    biller_code,
    service_code,
    service_name,
    field_name,
    field_label,
    field_type,
) in services:

    biller = catalog.get_biller_by_code(biller_code)

    existing_services = catalog.get_biller_services(
        biller["id"]
    )

    service = next(
        (
            item for item in existing_services
            if item["code"] == service_code
        ),
        None,
    )

    if service is None:
        service_id = catalog.add_biller_service(
            biller_id=biller["id"],
            code=service_code,
            name=service_name,
            min_amount=Decimal("5.00"),
            max_amount=Decimal("10000.00"),
        )
        print("Created service:", service_code)
    else:
        service_id = service["id"]
        print("Service already exists:", service_code)

    service = next(
        item
        for item in catalog.get_biller_services(biller["id"])
        if item["id"] == service_id
    )

    assert service["is_active"]
    assert service["min_amount"] == Decimal("5.00")
    assert service["max_amount"] == Decimal("10000.00")

    fields = catalog.get_service_input_fields(service_id)

    if not any(
        field["field_name"] == field_name
        for field in fields
    ):
        catalog.add_service_input_field(
            service_id=service_id,
            field_name=field_name,
            label=field_label,
            data_type=field_type,
            is_required=True,
        )

    fields = catalog.get_service_input_fields(service_id)

    assert any(
        field["field_name"] == field_name
        and field["is_required"]
        and field["data_type"] == field_type
        for field in fields
    )

    print("PASS:", service_code)
    print("Service ID:", service_id)
    print("Required fields:", fields)


print("\n===== 4. RETRIEVE BILLERS =====")

billers = catalog.get_all_billers()
codes = {biller["code"] for biller in billers}

assert {
    "ELECTROCO",
    "AQUACO",
    "TOPUPNET",
}.issubset(codes)

assert catalog.get_biller_by_code(" electroco ") is not None

print("PASS: Retrieve all billers")
print("PASS: Biller code normalization")


print("\n===== 5. VALIDATION TESTS =====")

expect_error(
    catalog.add_biller,
    code="ELECTROCO",
    name="Duplicate ElectroCo",
    protocol="REST_JSON",
    base_url="http://electroco:8000",
)

expect_error(
    catalog.add_biller,
    code="INVALID",
    name="Invalid Biller",
    protocol="INVALID_PROTOCOL",
    base_url="http://invalid:8000",
)

expect_error(
    catalog.add_biller,
    code="INVALID",
    name="Invalid Timeout",
    protocol="REST_JSON",
    base_url="http://invalid:8000",
    timeout_seconds=0,
)

electroco = catalog.get_biller_by_code("ELECTROCO")

expect_error(
    catalog.add_biller_service,
    biller_id=electroco["id"],
    code="INVALID_SERVICE",
    name="Invalid Service",
    min_amount=100,
    max_amount=5,
)

expect_error(
    catalog.add_biller_service,
    biller_id=electroco["id"],
    code="INVALID_SERVICE",
    name="Invalid Service",
    min_amount=-5,
    max_amount=100,
)

expect_error(
    catalog.update_biller,
    biller_id=electroco["id"],
    timeout_seconds=-1,
)

expect_error(
    catalog.update_biller,
    biller_id=electroco["id"],
    name=" ",
)

electricity = next(
    service
    for service in catalog.get_biller_services(electroco["id"])
    if service["code"] == "ELECTRICITY"
)

expect_error(
    catalog.add_service_input_field,
    service_id=electricity["id"],
    field_name="invalid_field",
    label="Invalid Field",
    data_type="INVALID_TYPE",
)


print("\n===== 6. UPDATE AND DISABLE BILLER =====")

test_code = "TEST_" + uuid4().hex[:10].upper()

test_biller_id = catalog.add_biller(
    code=test_code,
    name="Temporary Test Biller",
    protocol="REST_JSON",
    base_url="http://electroco:8000",
    timeout_seconds=10,
)

assert catalog.update_biller(
    biller_id=test_biller_id,
    name="Updated Test Biller",
    timeout_seconds=8,
)

updated = catalog.get_biller_by_code(test_code)

assert updated["name"] == "Updated Test Biller"
assert updated["timeout_seconds"] == 8

print("PASS: Update biller")

assert catalog.disable_biller(test_biller_id)

disabled = catalog.get_biller_by_code(test_code)

assert not disabled["is_active"]

print("PASS: Disable biller")

expect_error(create_biller_adapter, test_code)


print("\n===== 7. FACTORY TESTS =====")

expected_adapters = {
    "ELECTROCO": "ElectroCoAdapter",
    "AQUACO": "AquaCoAdapter",
    "TOPUPNET": "TopUpNetAdapter",
}

for code, expected_class in expected_adapters.items():
    adapter = create_biller_adapter(code)

    assert type(adapter).__name__ == expected_class
    assert adapter.timeout == 10

    print("PASS:", code, "->", expected_class)

expect_error(
    create_biller_adapter,
    "NONEXISTENT_BILLER",
)

print("\nALL BILLER CATALOG AND FACTORY TESTS PASSED!")
