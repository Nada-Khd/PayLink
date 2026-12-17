from app.payments.inquiry_service import create_bill_inquiry


def run_inquiry(customer_id, service_id, input_values):
    """Provide a consistent interface for the inquiry API."""

    try:
        inquiry = create_bill_inquiry(
            customer_id=customer_id,
            service_id=service_id,
            input_values=input_values,
        )

        if inquiry is None:
            return {
                "success": False,
                "message": "Inquiry could not be retrieved.",
            }

        if inquiry["status"] != "OK":
            return {
                "success": False,
                "message": "Biller inquiry failed.",
                "inquiry": inquiry,
            }

        return {
            "success": True,
            "inquiry": inquiry,
        }

    except (ValueError, TypeError) as error:
        return {
            "success": False,
            "message": str(error),
        }