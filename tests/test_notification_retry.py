import pytest

from app.notifications.channels import EmailChannel, SMSChannel
from app.notifications.retry import send_with_retry


@pytest.mark.parametrize("channel_class", [SMSChannel, EmailChannel])
@pytest.mark.parametrize(
    "provider_results, expected_status, expected_retries",
    [
        ([True], "SENT", 0),
        ([False, True], "SENT", 1),
        ([False, False, True], "SENT", 2),
        ([False, False, False, True], "SENT", 3),
        ([False, False, False, False], "UNDELIVERED", 3),
    ],
)
def test_send_with_retry(
    channel_class,
    provider_results,
    expected_status,
    expected_retries,
):
    responses = iter(provider_results)
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        return next(responses)

    channel = channel_class(fake_provider)

    result = send_with_retry(
        channel,
        "test-recipient",
        "Payment successful",
    )

    assert result.status == expected_status
    assert result.retry_count == expected_retries
    assert calls == [
        ("test-recipient", "Payment successful")
    ] * (expected_retries + 1)


def test_send_without_retries():
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        return False

    channel = SMSChannel(fake_provider)

    result = send_with_retry(
        channel,
        "01012345678",
        "Payment successful",
        max_retries=0,
    )

    assert result.status == "UNDELIVERED"
    assert result.retry_count == 0
    assert len(calls) == 1

@pytest.mark.parametrize("invalid_retries", [-1, 4])
def test_invalid_retry_limit(invalid_retries):
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        return True

    channel = SMSChannel(fake_provider)

    with pytest.raises(ValueError, match="max_retries"):
        send_with_retry(
            channel,
            "01012345678",
            "Payment successful",
            max_retries=invalid_retries,
        )

    assert calls == []


@pytest.mark.parametrize(
    "error_type",
    [ConnectionError, TimeoutError],
)
def test_retry_after_provider_exception(error_type):
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))

        if len(calls) == 1:
            raise error_type("Provider unavailable")

        return True

    channel = SMSChannel(fake_provider)

    result = send_with_retry(
        channel,
        "01012345678",
        "Payment successful",
    )

    assert result.status == "SENT"
    assert result.retry_count == 1
    assert len(calls) == 2


def test_provider_exceptions_exhaust_retries():
    calls = []

    def fake_provider(recipient, message):
        calls.append((recipient, message))
        raise ConnectionError("Provider unavailable")

    channel = SMSChannel(fake_provider)

    result = send_with_retry(
        channel,
        "01012345678",
        "Payment successful",
    )

    assert result.status == "UNDELIVERED"
    assert result.retry_count == 3
    assert len(calls) == 4