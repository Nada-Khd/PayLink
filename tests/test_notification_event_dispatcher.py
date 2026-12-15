from decimal import Decimal
from unittest.mock import Mock, patch

import pytest

from app.notifications import event_dispatcher as module
from app.notifications.event_dispatcher import (
    PaymentEventDispatcher,
    create_event_dispatcher,
    dispatch_payment_event,
)
from app.notifications.observer import (
    PaymentEvent,
    PaymentEventPublisher,
)


def make_event_data(status="COMPLETED"):

    return {
        "payment_event_id": 105,
        "payment_id": 10,
        "payment_reference": "PAY-TEST",
        "user_id": 1,
        "biller_name": "AquaCo",
        "amount": Decimal("100.00"),
        "fee": Decimal("5.00"),
        "total": Decimal("105.00"),
        "status": status,
        "reason": "Test reason",
    }


def test_dispatch_completed_event():

    publisher = Mock(
        spec=PaymentEventPublisher
    )

    dispatcher = PaymentEventDispatcher(
        publisher
    )

    with patch.object(
        module.repo,
        "get_payment_event",
        return_value=make_event_data(),
    ):

        dispatcher.dispatch(105)

    publisher.publish.assert_called_once_with(
        PaymentEvent(
            payment_reference="PAY-TEST",
            user_id=1,
            biller_name="AquaCo",
            amount=Decimal("100.00"),
            status="COMPLETED",
            reason="Test reason",
            event_id=105,
        )
    )


def test_dispatch_refund_uses_total():

    publisher = Mock(
        spec=PaymentEventPublisher
    )

    dispatcher = PaymentEventDispatcher(
        publisher
    )

    with patch.object(
        module.repo,
        "get_payment_event",
        return_value=make_event_data("REFUNDED"),
    ):

        dispatcher.dispatch(105)

    event = publisher.publish.call_args.args[0]

    assert event.amount == Decimal("105.00")
    assert event.status == "REFUNDED"
    assert event.event_id == 105


@pytest.mark.parametrize(
    "status",
    [
        "INITIATED",
        "FUNDS_HELD",
        "SENT_TO_BILLER",
    ],
)
def test_internal_states_are_ignored(status):

    publisher = Mock(
        spec=PaymentEventPublisher
    )

    dispatcher = PaymentEventDispatcher(
        publisher
    )

    with patch.object(
        module.repo,
        "get_payment_event",
        return_value=make_event_data(status),
    ):

        dispatcher.dispatch(105)

    publisher.publish.assert_not_called()


def test_missing_event_is_rejected():

    publisher = Mock(
        spec=PaymentEventPublisher
    )

    dispatcher = PaymentEventDispatcher(
        publisher
    )

    with patch.object(
        module.repo,
        "get_payment_event",
        return_value=None,
    ), pytest.raises(
        ValueError,
        match="Payment event not found",
    ):

        dispatcher.dispatch(105)

    publisher.publish.assert_not_called()


def test_dispatcher_factory_connects_observer():

    dispatcher = create_event_dispatcher()

    with (
        patch.object(
            module.repo,
            "get_payment_event",
            return_value=make_event_data(),
        ),
        patch.object(
            module.PersistentNotificationService,
            "process_event",
        ) as process_event,
    ):

        dispatcher.dispatch(105)

    process_event.assert_called_once_with(105)


def test_public_dispatch_function():

    dispatcher = Mock(
        spec=PaymentEventDispatcher
    )

    with patch.object(
        module,
        "create_event_dispatcher",
        return_value=dispatcher,
    ):

        dispatch_payment_event(105)

    dispatcher.dispatch.assert_called_once_with(
        105
    )


def test_dispatch_failure_does_not_escape():

    dispatcher = Mock(
        spec=PaymentEventDispatcher
    )

    dispatcher.dispatch.side_effect = RuntimeError(
        "Notification failure"
    )

    with patch.object(
        module,
        "create_event_dispatcher",
        return_value=dispatcher,
    ):

        dispatch_payment_event(105)

    dispatcher.dispatch.assert_called_once_with(
        105
    )


def test_dispatcher_creation_failure_does_not_escape():

    with patch.object(
        module,
        "create_event_dispatcher",
        side_effect=RuntimeError(
            "Configuration failure"
        ),
    ) as factory:

        dispatch_payment_event(105)

    factory.assert_called_once_with()

def test_committed_event_dispatch_enabled(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_NOTIFICATIONS_ENABLED",
        "true",
    )

    with patch.object(
        module,
        "dispatch_payment_event",
    ) as dispatch:

        module.dispatch_committed_payment_event(105)

    dispatch.assert_called_once_with(105)


def test_committed_event_dispatch_disabled(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_NOTIFICATIONS_ENABLED",
        "false",
    )

    with patch.object(
        module,
        "dispatch_payment_event",
    ) as dispatch:

        module.dispatch_committed_payment_event(105)

    dispatch.assert_not_called()


def test_committed_event_disabled_by_default(monkeypatch):

    monkeypatch.delenv(
        "PAYLINK_NOTIFICATIONS_ENABLED",
        raising=False,
    )

    with patch.object(
        module,
        "dispatch_payment_event",
    ) as dispatch:

        module.dispatch_committed_payment_event(105)

    dispatch.assert_not_called()


def test_missing_committed_event_is_ignored(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_NOTIFICATIONS_ENABLED",
        "true",
    )

    with patch.object(
        module,
        "dispatch_payment_event",
    ) as dispatch:

        module.dispatch_committed_payment_event(None)

    dispatch.assert_not_called()


def test_enabled_configuration_is_normalized(monkeypatch):

    monkeypatch.setenv(
        "PAYLINK_NOTIFICATIONS_ENABLED",
        " TRUE ",
    )

    with patch.object(
        module,
        "dispatch_payment_event",
    ) as dispatch:

        module.dispatch_committed_payment_event(105)

    dispatch.assert_called_once_with(105)