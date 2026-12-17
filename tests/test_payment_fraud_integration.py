
from contextlib import contextmanager

from app.payments import payment_repository


class FakeConnection:
    def execute(self, *args, **kwargs):
        raise AssertionError(
            "A rejected payment must not execute an INSERT."
        )


class FakeEngine:
    def __init__(self):
        self.connection = FakeConnection()
        self.committed = False
        self.rolled_back = False

    @contextmanager
    def begin(self):
        try:
            yield self.connection
        except Exception:
            self.rolled_back = True
            raise
        else:
            self.committed = True


def run_rejected_payment(monkeypatch, reason):
    fake_engine = FakeEngine()
    block_was_applied = {"value": False}

    def fake_fraud_check(connection, user_id, total):
        if reason == "PAYMENT_VELOCITY_EXCEEDED":
            block_was_applied["value"] = True

        return {
            "allowed": False,
            "reason": reason,
        }

    monkeypatch.setattr(
        payment_repository,
        "engine",
        fake_engine,
    )

    monkeypatch.setattr(
        payment_repository,
        "check_payment_fraud",
        fake_fraud_check,
    )

    result = payment_repository.create_payment(
        payer_user_id=10,
        wallet_id=20,
        inquiry={"total": "100.00"},
        idempotency_key="fraud-test-key",
    )

    return result, fake_engine, block_was_applied


def test_rejected_payment_is_not_inserted(monkeypatch):
    result, fake_engine, _ = run_rejected_payment(
        monkeypatch,
        "DAILY_LIMIT_EXCEEDED",
    )

    assert result["success"] is False
    assert result["fraud_rejected"] is True
    assert result["message"] == "DAILY_LIMIT_EXCEEDED"

    assert fake_engine.committed is True
    assert fake_engine.rolled_back is False


def test_velocity_block_is_committed_when_payment_is_rejected(
    monkeypatch,
):
    result, fake_engine, block_was_applied = run_rejected_payment(
        monkeypatch,
        "PAYMENT_VELOCITY_EXCEEDED",
    )

    assert result["success"] is False
    assert result["fraud_rejected"] is True

    assert block_was_applied["value"] is True
    assert fake_engine.committed is True
    assert fake_engine.rolled_back is False
