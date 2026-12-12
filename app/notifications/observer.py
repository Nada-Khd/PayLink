import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PaymentEvent:
    payment_reference: str
    user_id: int
    biller_name: str
    amount: Decimal
    status: str
    reason: str | None = None
    event_id: int | None = None


class PaymentObserver(ABC):

    @abstractmethod
    def update(self, event: PaymentEvent) -> None:
        pass


class PaymentEventPublisher:

    def __init__(self):
        self._observers: list[PaymentObserver] = []

    def subscribe(self, observer: PaymentObserver) -> None:
        if observer not in self._observers:
            self._observers.append(observer)

    def unsubscribe(self, observer: PaymentObserver) -> None:
        if observer in self._observers:
            self._observers.remove(observer)

    def publish(self, event: PaymentEvent) -> None:
        for observer in self._observers.copy():
            try:
                observer.update(event)
            except Exception:
                logger.exception("Payment observer failed")