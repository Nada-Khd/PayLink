import pytest

from app.notifications.providers import mock_sms_provider


def test_mock_sms_success(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_SMS_MODE",
        "success",
    )

    assert mock_sms_provider(
        "TEST-PHONE",
        "Test message",
    ) is True


def test_mock_sms_failure(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_SMS_MODE",
        "failure",
    )

    assert mock_sms_provider(
        "TEST-PHONE",
        "Test message",
    ) is False


def test_mock_sms_timeout(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_SMS_MODE",
        "timeout",
    )

    with pytest.raises(TimeoutError):

        mock_sms_provider(
            "TEST-PHONE",
            "Test message",
        )


def test_mock_sms_disabled_by_default(monkeypatch):

    monkeypatch.delenv(
        "PAYLINK_SMS_MODE",
        raising=False,
    )

    assert mock_sms_provider(
        "TEST-PHONE",
        "Test message",
    ) is False


def test_mock_sms_invalid_mode(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_SMS_MODE",
        "invalid",
    )

    with pytest.raises(ValueError):

        mock_sms_provider(
            "TEST-PHONE",
            "Test message",
        )