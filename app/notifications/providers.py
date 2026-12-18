
import logging
import os

logger = logging.getLogger(__name__)


def mock_sms_provider(
    recipient: str,
    message: str,
) -> bool:

    mode = os.getenv(
        "PAYLINK_SMS_MODE",
        "disabled",
    ).strip().lower()

    if mode == "success":
        logger.info("Mock SMS delivery succeeded.")
        return True

    if mode == "failure":
        logger.warning("Mock SMS delivery failed.")
        return False

    if mode == "timeout":
        raise TimeoutError(
            "Mock SMS provider timed out."
        )

    if mode == "disabled":
        logger.warning("Mock SMS provider is disabled.")
        return False

    raise ValueError(
        f"Unsupported SMS provider mode: {mode}"
    )


def mock_push_provider(
    recipient: str,
    message: str,
) -> bool:

    if not recipient or not message:
        return False

    logger.info("Mock push delivery succeeded.")

    return True
