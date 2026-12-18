from unittest.mock import patch

import httpx
import pytest

from app.billers.electroco_adapter import ElectroCoAdapter

REFERENCE = "PAY-TEST-001"


@pytest.fixture
def adapter():
    return ElectroCoAdapter(
        base_url="http://electroco:8000",
        signing_secret="test-secret"
    )


def make_response(status_code, data):

    return httpx.Response(
        status_code=status_code,
        json=data,
        request=httpx.Request(
            "POST",
            "http://electroco:8000/v2/payments/status"
        )
    )


@pytest.mark.parametrize(
    ("biller_status", "expected_status"),
    [
        ("SUCCESS", "SUCCESS"),
        ("FAILED", "FAILED"),
        ("REJECTED", "FAILED"),
        ("PENDING", "UNKNOWN"),
        ("PROCESSING", "UNKNOWN"),
        ("UNKNOWN", "UNKNOWN"),
        ("NOT_FOUND", "UNKNOWN"),
        ("INVALID", "UNKNOWN"),
    ]
)
def test_electroco_status_mapping(
    adapter,
    biller_status,
    expected_status
):
    response = make_response(
        200,
        {
            "status": biller_status,
            "clientReference": REFERENCE,
            "transactionId": "ELEC-TXN-001"
        }
    )

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == expected_status


def test_electroco_status_request(adapter):

    response = make_response(
        200,
        {
            "status": "SUCCESS",
            "clientReference": REFERENCE,
            "transactionId": "ELEC-TXN-001"
        }
    )

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        return_value=response
    ) as post:

        result = adapter.query_status(REFERENCE)

        payload = {
            "clientReference": REFERENCE
        }

        post.assert_called_once_with(
            "http://electroco:8000/v2/payments/status",
            json=payload,
            headers=adapter._headers(payload),
            timeout=adapter.timeout
        )

    assert result.status == "SUCCESS"
    assert result.external_reference == "ELEC-TXN-001"


@pytest.mark.parametrize(
    "status_code",
    [400, 401, 404, 500, 503]
)
def test_electroco_http_errors(adapter, status_code):

    response = make_response(
        status_code,
        {
            "status": "FAILED",
            "clientReference": REFERENCE
        }
    )

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_electroco_status_timeout(adapter):

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        side_effect=httpx.ReadTimeout("Timeout")
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_electroco_status_connection_error(adapter):

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        side_effect=httpx.ConnectError("Connection failed")
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_electroco_invalid_json(adapter):

    response = httpx.Response(
        200,
        content=b"invalid json",
        request=httpx.Request(
            "POST",
            "http://electroco:8000/v2/payments/status"
        )
    )

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_electroco_invalid_response_type(adapter):

    response = make_response(
        200,
        ["SUCCESS"]
    )

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_electroco_wrong_reference(adapter):

    response = make_response(
        200,
        {
            "status": "SUCCESS",
            "clientReference": "WRONG-REFERENCE"
        }
    )

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_electroco_missing_response_reference(adapter):

    response = make_response(
        200,
        {"status": "SUCCESS"}
    )

    with patch(
        "app.billers.electroco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


@pytest.mark.parametrize(
    "reference",
    ["", "   ", None, 123]
)
def test_electroco_invalid_reference(adapter, reference):

    with patch(
        "app.billers.electroco_adapter.httpx.post"
    ) as post:

        result = adapter.query_status(reference)

        post.assert_not_called()

    assert result.status == "UNKNOWN"
