import xml.etree.ElementTree as ET
from unittest.mock import patch

import httpx
import pytest

from app.billers.aquaco_adapter import AquaCoAdapter

REFERENCE = "PAY-AQUA-001"


@pytest.fixture
def adapter():

    return AquaCoAdapter(
        base_url="http://aquaco:8000"
    )


def make_response(
    status="SUCCESS",
    reference=REFERENCE,
    status_code=200
):
    envelope = ET.Element("Envelope")
    body = ET.SubElement(envelope, "Body")
    result = ET.SubElement(body, "Response")

    ET.SubElement(result, "Status").text = status
    ET.SubElement(result, "Message").text = "Test response"
    ET.SubElement(result, "TransactionId").text = "AQUA-TXN-001"

    if reference is not None:
        ET.SubElement(
            result,
            "ClientReference"
        ).text = reference

    return httpx.Response(
        status_code,
        content=ET.tostring(envelope),
        request=httpx.Request(
            "POST",
            "http://aquaco:8000/soap"
        )
    )


@pytest.mark.parametrize(
    ("status", "expected"),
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
def test_status_mapping(adapter, status, expected):

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        return_value=make_response(status)
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == expected


def test_soap_request(adapter):

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        return_value=make_response()
    ) as post:

        result = adapter.query_status(REFERENCE)

    post.assert_called_once()

    args = post.call_args.args
    kwargs = post.call_args.kwargs

    assert args[0] == "http://aquaco:8000/soap"

    assert kwargs["headers"] == {
        "Content-Type": "text/xml"
    }

    assert kwargs["timeout"] == adapter.timeout

    root = ET.fromstring(kwargs["content"])

    operation = root.find(".//WaterPaymentStatus")

    assert operation is not None

    assert (
        operation.findtext("ClientReference")
        == REFERENCE
    )

    assert operation.find("AccountNumber") is None
    assert operation.find("Amount") is None

    assert root.find(".//WaterPayment") is None

    assert result.status == "SUCCESS"
    assert result.external_reference == "AQUA-TXN-001"


@pytest.mark.parametrize(
    "status_code",
    [400, 401, 404, 500, 503]
)
def test_http_errors(adapter, status_code):

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        return_value=make_response(
            status="FAILED",
            status_code=status_code
        )
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_timeout(adapter):

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        side_effect=httpx.ReadTimeout("Timeout")
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_connection_error(adapter):

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        side_effect=httpx.ConnectError("Connection failed")
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_invalid_xml(adapter):

    response = httpx.Response(
        200,
        content=b"Invalid XML",
        request=httpx.Request(
            "POST",
            "http://aquaco:8000/soap"
        )
    )

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_invalid_amount(adapter):

    response = httpx.Response(
        200,
        content=(
            "<Envelope><Body><Response>"
            "<Status>SUCCESS</Status>"
            "<ClientReference>PAY-AQUA-001</ClientReference>"
            "<BillAmount>INVALID</BillAmount>"
            "</Response></Body></Envelope>"
        ),
        request=httpx.Request(
            "POST",
            "http://aquaco:8000/soap"
        )
    )

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


@pytest.mark.parametrize(
    "reference",
    ["WRONG-REFERENCE", None]
)
def test_response_reference(adapter, reference):

    with patch(
        "app.billers.aquaco_adapter.httpx.post",
        return_value=make_response(
            reference=reference
        )
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


@pytest.mark.parametrize(
    "reference",
    ["", "   ", None, 123]
)
def test_invalid_reference(adapter, reference):

    with patch(
        "app.billers.aquaco_adapter.httpx.post"
    ) as post:

        result = adapter.query_status(reference)

        post.assert_not_called()

    assert result.status == "UNKNOWN"