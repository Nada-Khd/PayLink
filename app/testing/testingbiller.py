
from app.billers import biller_service


def register_billers():

    billers = [
        {
            "code": "ELECTROCO",
            "name": "ElectroCo",
            "protocol": "REST_JSON",
            "base_url": "http://127.0.0.1:8001",
            "timeout_seconds": 5
        },
        {
            "code": "AQUACO",
            "name": "AquaCo",
            "protocol": "SOAP_XML",
            "base_url": "http://127.0.0.1:8002",
            "timeout_seconds": 5
        },
        {
            "code": "TOPUPNET",
            "name": "TopUpNet",
            "protocol": "ASYNC_JSON",
            "base_url": "http://127.0.0.1:8003",
            "timeout_seconds": 5
        }
    ]

    for biller_data in billers:
        existing = biller_service.get_biller_by_code(
            biller_data["code"]
        )

        if existing is not None:
            print(
                biller_data["code"],
                "already exists. Skipping."
            )
            continue

        biller_id = biller_service.add_biller(
            **biller_data
        )

        print(
            "Added biller:",
            biller_data["name"],
            "ID:",
            biller_id
        )


def register_services():

    biller_service_data = [
        {
            "biller_code": "ELECTROCO",
            "service_code": "ELECTRICITY",
            "service_name": "Electricity Payment",
            "min_amount": 1,
            "max_amount": 1000
        },
        {
            "biller_code": "AQUACO",
            "service_code": "WATER",
            "service_name": "Water Payment",
            "min_amount": 1,
            "max_amount": 1000
        },
        {
            "biller_code": "TOPUPNET",
            "service_code": "MOBILE_TOPUP",
            "service_name": "Mobile Top-up",
            "min_amount": 1,
            "max_amount": 500
        }
    ]

    for service_data in biller_service_data:

        biller = biller_service.get_biller_by_code(
            service_data["biller_code"]
        )

        if biller is None:
            print(
                "Biller not found:",
                service_data["biller_code"]
            )
            continue

        existing_services = biller_service.get_biller_services(
            biller["id"]
        )

        already_exists = any(
            service["code"] == service_data["service_code"]
            for service in existing_services
        )

        if already_exists:
            print(
                service_data["service_code"],
                "already exists. Skipping."
            )
            continue

        service_id = biller_service.add_biller_service(
            biller_id=biller["id"],
            code=service_data["service_code"],
            name=service_data["service_name"],
            min_amount=service_data["min_amount"],
            max_amount=service_data["max_amount"]
        )

        print(
            "Added service:",
            service_data["service_name"],
            "ID:",
            service_id
        )

        if service_data["service_code"] == "ELECTRICITY":
            biller_service.add_service_input_field(
                service_id,
                "account_number",
                "Account Number",
                "TEXT",
                True
            )

        elif service_data["service_code"] == "WATER":
            biller_service.add_service_input_field(
                service_id,
                "account_number",
                "Water Account Number",
                "TEXT",
                True
            )

        elif service_data["service_code"] == "MOBILE_TOPUP":
            biller_service.add_service_input_field(
                service_id,
                "phone_number",
                "Mobile Phone Number",
                "PHONE",
                True
            )


if __name__ == "__main__":
    print("Registering PayLink billers...")

    register_billers()

    print("\nRegistering biller services...")

    register_services()

    print("\nBiller registration finished.")
