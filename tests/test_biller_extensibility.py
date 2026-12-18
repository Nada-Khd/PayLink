import sys
from decimal import Decimal

from app.billers import factory
from app.billers.biller_adapter import BillerAdapter


def test_new_biller_without_changing_factory(tmp_path, monkeypatch):
    module_name = "netco_test_adapter"
    qualified_name = f"app.billers.{module_name}"

    adapter_file = tmp_path / f"{module_name}.py"

    adapter_file.write_text(
        """
from decimal import Decimal
from app.billers.biller_adapter import BillerAdapter, BillerResponse


class NetCoAdapter(BillerAdapter):
    BILLER_CODE = "NETCO"

    @classmethod
    def from_biller_config(cls, biller):
        return cls(biller["base_url"])

    def __init__(self, base_url):
        self.base_url = base_url

    def inquire(self, account_number, **kwargs):
        return BillerResponse(
            status="SUCCESS",
            message="Internet bill found.",
            amount=Decimal("150.00")
        )

    def pay(self, account_number, amount, client_reference, **kwargs):
        return BillerResponse(
            status="SUCCESS",
            message="Internet bill paid.",
            external_reference=f"NETCO-{client_reference}",
            amount=amount
        )
""",
        encoding="utf-8",
    )

    import app.billers as biller_package

    monkeypatch.setattr(
        biller_package,
        "__path__",
        [*biller_package.__path__, str(tmp_path)],
    )

    monkeypatch.setattr(
        factory,
        "biller_package_path",
        biller_package.__path__,
    )

    def get_biller(code):
        assert code == "NETCO"
        return {
            "code": "NETCO",
            "is_active": True,
            "base_url": "http://netco:8000",
            "timeout_seconds": 5,
        }

    monkeypatch.setattr(
        factory.biller_repository,
        "get_biller_by_code",
        get_biller,
    )

    try:
        adapter = factory.create_biller_adapter("NETCO")

        assert isinstance(adapter, BillerAdapter)
        assert adapter.BILLER_CODE == "NETCO"
        assert adapter.base_url == "http://netco:8000"

        inquiry = adapter.inquire("NET-123")

        assert inquiry.status == "SUCCESS"
        assert inquiry.amount == Decimal("150.00")

        payment = adapter.pay(
            account_number="NET-123",
            amount=inquiry.amount,
            client_reference="TEST-001",
        )

        assert payment.status == "SUCCESS"
        assert payment.amount == Decimal("150.00")
        assert payment.external_reference == "NETCO-TEST-001"

    finally:
        sys.modules.pop(qualified_name, None)
        if hasattr(biller_package, module_name):
            delattr(biller_package, module_name)
