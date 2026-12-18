from unittest.mock import patch

import httpx
import pytest

from app.billers.topupnet_adapter import TopUpNetAdapter

REFERENCE = "PAY-TOPUP-001"


@pytest.fixture
def adapter():

    return TopUpNetAdapter(
        base_url="http://topupnet:8000",
        callback_url="http://api:8000/callbacks/topupnet"
    )


def make_response(status_code, data):

    return httpx.Response(
        status_code=status_code,
        json=data,
        request=httpx.Request(
            "GET",
            "http://topupnet:8000/v1/topups/status"
        )
    )


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("SUCCESS", "SUCCESS"),
        ("COMPLETED", "SUCCESS"),
        ("FAILED", "FAILED"),
        ("REJECTED", "FAILED"),
        ("ACCEPTED", "UNKNOWN"),
        ("PENDING", "UNKNOWN"),
        ("PROCESSING", "UNKNOWN"),
        ("UNKNOWN", "UNKNOWN"),
        ("NOT_FOUND", "UNKNOWN"),
        ("INVALID", "UNKNOWN"),
    ]
)
def test_status_mapping(adapter, status, expected):

    response = make_response(
        200,
        {
            "status": status,
            "clientReference": REFERENCE,
            "externalReference": "TOPUP-001"
        }
    )

    with patch(
        "app.billers.topupnet_adapter.httpx.get",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == expected


def test_status_request(adapter):

    response = make_response(
        200,
        {
            "status": "SUCCESS",
            "clientReference": REFERENCE,
            "externalReference": "TOPUP-001"
        }
    )

    with (
        patch(
            "app.billers.topupnet_adapter.httpx.get",
            return_value=response
        ) as get,
        patch(
            "app.billers.topupnet_adapter.httpx.post"
        ) as post
    ):

        result = adapter.query_status(REFERENCE)

        get.assert_called_once_with(
            "http://topupnet:8000/v1/topups/status",
            params={
                "clientReference": REFERENCE
            },
            timeout=adapter.timeout
        )

        post.assert_not_called()

    assert result.status == "SUCCESS"
    assert result.external_reference == "TOPUP-001"


@pytest.mark.parametrize(
    "status_code",
    [400, 401, 404, 500, 503]
)
def test_http_errors(adapter, status_code):

    response = make_response(
        status_code,
        {
            "status": "FAILED",
            "clientReference": REFERENCE
        }
    )

    with patch(
        "app.billers.topupnet_adapter.httpx.get",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_timeout(adapter):

    with patch(
        "app.billers.topupnet_adapter.httpx.get",
        side_effect=httpx.ReadTimeout("Timeout")
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_connection_error(adapter):

    with patch(
        "app.billers.topupnet_adapter.httpx.get",
        side_effect=httpx.ConnectError("Connection failed")
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_invalid_json(adapter):

    response = httpx.Response(
        200,
        content=b"Invalid JSON",
        request=httpx.Request(
            "GET",
            "http://topupnet:8000/v1/topups/status"
        )
    )

    with patch(
        "app.billers.topupnet_adapter.httpx.get",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


def test_invalid_response_type(adapter):

    response = make_response(
        200,
        ["SUCCESS"]
    )

    with patch(
        "app.billers.topupnet_adapter.httpx.get",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


@pytest.mark.parametrize(
    "reference",
    ["WRONG-REFERENCE", None]
)
def test_response_reference(adapter, reference):

    response = make_response(
        200,
        {
            "status": "SUCCESS",
            "clientReference": reference
        }
    )

    with patch(
        "app.billers.topupnet_adapter.httpx.get",
        return_value=response
    ):
        result = adapter.query_status(REFERENCE)

    assert result.status == "UNKNOWN"


@pytest.mark.parametrize(
    "reference",
    ["", "   ", None, 123]
)
def test_invalid_reference(adapter, reference):

    with patch(
        "app.billers.topupnet_adapter.httpx.get"
    ) as get:

        result = adapter.query_status(reference)

        get.assert_not_called()

    assert result.status == "UNKNOWN"