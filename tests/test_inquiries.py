
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.billers.biller_adapter import BillerResponse
from app.payments.inquiry_service import create_bill_inquiry


@patch("app.payments.inquiry_service.get_inquiry_by_id")
@patch("app.payments.inquiry_service.create_inquiry")
@patch("app.payments.inquiry_service.calculate_fee")
@patch("app.payments.inquiry_service.create_biller_adapter")
@patch("app.payments.inquiry_service.biller_repository")
def test_successful_electricity_inquiry(
    mock_repository,
    mock_adapter_factory,
    mock_calculate_fee,
    mock_create_inquiry,
    mock_get_inquiry
):
    mock_repository.get_customer_user.return_value = {
        "id": 5,
        "role": "CUSTOMER",
        "status": "ACTIVE"
    }

    mock_repository.get_service_for_inquiry.return_value = {
        "service_id": 1,
        "biller_code": "ELECTROCO",
        "service_is_active": True,
        "biller_is_active": True,
        "fee_rule_id": 1,
        "fee_rule_name": "ELECTRICITY",
        "min_amount": Decimal("1.00"),
        "max_amount": Decimal("10000.00")
    }

    mock_repository.get_service_input_fields.return_value = [
        {
            "field_name": "account_number",
            "label": "Account Number",
            "data_type": "TEXT",
            "is_required": True
        }
    ]

    mock_adapter = mock_adapter_factory.return_value
    mock_adapter.inquire.return_value = BillerResponse(
        status="SUCCESS",
        message="Inquiry successful",
        amount=Decimal("100.00")
    )

    mock_calculate_fee.return_value = Decimal("2.50")
    mock_create_inquiry.return_value = 10
    mock_get_inquiry.return_value = {
        "id": 10,
        "amount_due": Decimal("100.00"),
        "fee": Decimal("2.50"),
        "total": Decimal("102.50"),
        "status": "OK"
    }

    result = create_bill_inquiry(
        customer_id=5,
        service_id=1,
        input_values={"account_number": "123456"}
    )

    assert result["id"] == 10
    assert result["amount_due"] == Decimal("100.00")
    assert result["fee"] == Decimal("2.50")
    assert result["total"] == Decimal("102.50")
    assert result["status"] == "OK"

    mock_create_inquiry.assert_called_once()


@patch("app.payments.inquiry_service.biller_repository")
def test_rejects_missing_required_input(mock_repository):
    mock_repository.get_service_for_inquiry.return_value = {
        "service_id": 1,
        "biller_code": "ELECTROCO",
        "service_is_active": True,
        "biller_is_active": True,
        "fee_rule_id": 1,
        "fee_rule_name": "ELECTRICITY",
        "min_amount": Decimal("1.00"),
        "max_amount": Decimal("10000.00")
    }

    mock_repository.get_service_input_fields.return_value = [
        {
            "field_name": "account_number",
            "label": "Account Number",
            "data_type": "TEXT",
            "is_required": True
        }
    ]

    with pytest.raises(ValueError, match="Account Number is required"):
        create_bill_inquiry(
            customer_id=5,
            service_id=1,
            input_values={}
        )


@patch("app.payments.inquiry_service.biller_repository")
def test_rejects_disabled_service(mock_repository):
    mock_repository.get_service_for_inquiry.return_value = {
        "service_id": 1,
        "service_is_active": False,
        "biller_is_active": True
    }

    with pytest.raises(ValueError, match="service is currently disabled"):
        create_bill_inquiry(
            customer_id=5,
            service_id=1,
            input_values={"account_number": "123456"}
        )


@patch("app.payments.inquiry_service.biller_repository")
def test_rejects_missing_service(mock_repository):
    mock_repository.get_service_for_inquiry.return_value = None

    with pytest.raises(ValueError, match="Service does not exist"):
        create_bill_inquiry(
            customer_id=5,
            service_id=1,
            input_values={"account_number": "123456"}
        )
