from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class PaymentEvent:
    payment_reference: str
    user_id: int
    biller_name: str
    amount: Decimal
    status: str
    reason: str | None = None


class PaymentObserver(ABC):

    @abstractmethod
    def update(self, event: PaymentEvent) -> None:
        pass


class PaymentEventPublisher:

    def __init__(self):
        self._observers: list[PaymentObserver] = []

    def subscribe(self, observer: PaymentObserver) -> None:
        raise NotImplementedError

    def unsubscribe(self, observer: PaymentObserver) -> None:
        raise NotImplementedError

    def publish(self, event: PaymentEvent) -> None:
        raise NotImplementedError