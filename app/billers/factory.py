"""Discover biller adapters automatically.

To add a biller, add a module in app/billers containing a BillerAdapter
subclass with BILLER_CODE and from_biller_config(biller). Add its database
biller row/service configuration. This factory does not need editing.
"""
import importlib
import inspect
import logging
import pkgutil

from app.billers import __path__ as biller_package_path
from app.billers import biller_repository
from app.billers.biller_adapter import BillerAdapter

logger = logging.getLogger(__name__)


def _discover_adapters():
    adapters = {}
    for module_info in pkgutil.iter_modules(biller_package_path):
        module_name = module_info.name
        if module_name in {"factory", "biller_adapter", "biller_repository",
                           "biller_service", "callbacks", "catalog_api",
                           "inquiry_api", "inquiry_service"}:
            continue
        try:
            module = importlib.import_module(f"app.billers.{module_name}")
        except Exception:
            # A broken optional adapter must not disable the other billers.
            logger.exception("Could not load biller adapter module %s", module_name)
            continue
        for _, candidate in inspect.getmembers(module, inspect.isclass):
            if (
                candidate is not BillerAdapter
                and issubclass(candidate, BillerAdapter)
                and candidate.__module__ == module.__name__
            ):
                code = getattr(candidate, "BILLER_CODE", None)
                if code:
                    adapters[str(code).upper()] = candidate
    return adapters


def create_biller_adapter(biller_code):
    code = str(biller_code).strip().upper()
    biller = biller_repository.get_biller_by_code(code)
    if biller is None:
        raise ValueError("Biller does not exist.")
    if not biller["is_active"]:
        raise ValueError("This biller is currently disabled.")

    adapter_class = _discover_adapters().get(code)
    if adapter_class is None:
        raise ValueError(
            f"No adapter module is registered for biller: {code}. "
            "Add a BillerAdapter subclass with BILLER_CODE."
        )
    if not hasattr(adapter_class, "from_biller_config"):
        raise ValueError(
            f"Adapter {adapter_class.__name__} must implement from_biller_config()."
        )
    return adapter_class.from_biller_config(biller)
