from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class BillerResponse:
    status: str
    message: str
    external_reference: str | None = None
    amount: Decimal | None = None
    raw_response: dict | None = None


class BillerAdapter(ABC):

    @abstractmethod
    def inquire(
        self,
        account_number: str,
        **kwargs
    ) -> BillerResponse:
        pass

    @abstractmethod
    def pay(
        self,
        account_number: str,
        amount: Decimal,
        client_reference: str,
        **kwargs
    ) -> BillerResponse:
        pass

    def query_status(
        self,
        client_reference: str,
        **kwargs
    ) -> BillerResponse:

        return BillerResponse(
            status="UNKNOWN",
            message="Payment status query is not supported by this biller."
        )