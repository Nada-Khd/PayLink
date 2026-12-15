from collections.abc import Callable
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path

from app.reconciliation.persistent_service import (
    PersistentReconciliationService,
)


def require_reconciliation_access():
    raise HTTPException(
        status_code=503,
        detail="Reconciliation authorization is not configured.",
    )


def create_reconciliation_router(
    authorize: Callable = require_reconciliation_access,
) -> APIRouter:

    router = APIRouter(
        prefix="/reconciliation",
        tags=["Reconciliation"],
        dependencies=[Depends(authorize)],
    )

    service = PersistentReconciliationService()

    @router.get("/reports/{biller_id}/{report_date}")
    def get_report(
        biller_id: Annotated[int, Path(gt=0)],
        report_date: date,
    ):
        result = service.retrieve_report(
            biller_id,
            report_date,
        )

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Reconciliation report not found.",
            )

        return result

    return router