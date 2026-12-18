from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.audit.audit_repository import write_audit
from app.auth import get_current_admin
from app.billers import biller_repository, biller_service

router = APIRouter(prefix="/api", tags=["Biller Catalog"])


def require_admin(
    admin: Annotated[dict, Depends(get_current_admin)],
):
    return admin["id"]


AdminID = Annotated[int, Depends(require_admin)]


class BillerCreate(BaseModel):
    code: str
    name: str
    protocol: str
    base_url: str
    timeout_seconds: int = Field(default=10, ge=1, le=60)


class BillerUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    timeout_seconds: int | None = Field(default=None, ge=1, le=60)


class ServiceCreate(BaseModel):
    code: str
    name: str
    min_amount: Decimal
    max_amount: Decimal
    fee_rule_id: int


class ServiceUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    fee_rule_id: int | None = None


class InputFieldCreate(BaseModel):
    field_name: str
    label: str
    data_type: str = "TEXT"
    is_required: bool = True


@router.get("/catalog")
def customer_catalog():
    return {"success": True, "billers": biller_service.get_customer_catalog()}


@router.get("/admin/billers")
def admin_list_billers(_admin: AdminID):
    return {"success": True, "billers": biller_service.get_all_billers()}




@router.get("/admin/billers/{biller_id}/services")
def admin_list_services(biller_id: int, _admin: AdminID):
    if biller_repository.get_biller_by_code_for_id(biller_id) is None:
        raise HTTPException(status_code=404, detail="Biller not found.")
    return {
        "success": True,
        "services": biller_repository.get_biller_services(biller_id)
    }


@router.get("/admin/services/{service_id}/input-fields")
def admin_list_input_fields(service_id: int, _admin: AdminID):
    if biller_repository.get_service_with_biller(service_id) is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    return {
        "success": True,
        "input_fields": biller_service.get_service_input_fields(service_id)
    }


@router.post("/admin/billers", status_code=201)
def admin_add_biller(body: BillerCreate, admin_id: AdminID):
    try:
        biller_id = biller_service.add_biller(**body.model_dump())
        write_audit(admin_id, "BILLER_CREATED", "BILLER", biller_id,
                    new_value=body.model_dump())
        return {"success": True, "biller_id": biller_id}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.patch("/admin/billers/{biller_id}")
def admin_edit_biller(biller_id: int, body: BillerUpdate, admin_id: AdminID):
    old = biller_repository.get_biller_by_code_for_id(biller_id)
    if old is None:
        raise HTTPException(status_code=404, detail="Biller not found.")
    changes = {key: value for key, value in body.model_dump(exclude_unset=True).items() if value is not None}
    try:
        changed = biller_service.update_biller(biller_id, **changes)
        if changed:
            write_audit(admin_id, "BILLER_UPDATED", "BILLER", biller_id,
                        old_value=old, new_value=changes)
        return {"success": True, "updated": changed}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/admin/billers/{biller_id}/disable")
def admin_disable_biller(biller_id: int, admin_id: AdminID):
    old = biller_repository.get_biller_by_code_for_id(biller_id)
    if old is None:
        raise HTTPException(status_code=404, detail="Biller not found.")
    changed = biller_service.disable_biller(biller_id)
    if changed:
        write_audit(admin_id, "BILLER_DISABLED", "BILLER", biller_id,
                    old_value=old, new_value={"is_active": False})
    return {"success": True, "disabled": changed}


@router.post("/admin/billers/{biller_id}/services", status_code=201)
def admin_add_service(biller_id: int, body: ServiceCreate, admin_id: AdminID):
    try:
        service_id = biller_service.add_biller_service(
            biller_id=biller_id, **body.model_dump()
        )
        write_audit(admin_id, "BILLER_SERVICE_CREATED", "BILLER_SERVICE", service_id,
                    new_value=body.model_dump())
        return {"success": True, "service_id": service_id}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.patch("/admin/services/{service_id}")
def admin_edit_service(service_id: int, body: ServiceUpdate, admin_id: AdminID):
    old = biller_repository.get_service_with_biller(service_id)
    if old is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    changes = {key: value for key, value in body.model_dump(exclude_unset=True).items() if value is not None}
    try:
        changed = biller_service.update_biller_service(service_id, **changes)
        if changed:
            write_audit(admin_id, "BILLER_SERVICE_UPDATED", "BILLER_SERVICE", service_id,
                        old_value=old, new_value=changes)
        return {"success": True, "updated": changed}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/admin/services/{service_id}/disable")
def admin_disable_service(service_id: int, admin_id: AdminID):
    old = biller_repository.get_service_with_biller(service_id)
    if old is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    changed = biller_service.disable_biller_service(service_id)
    if changed:
        write_audit(admin_id, "BILLER_SERVICE_DISABLED", "BILLER_SERVICE", service_id,
                    old_value=old, new_value={"is_active": False})
    return {"success": True, "disabled": changed}


@router.post("/admin/services/{service_id}/input-fields", status_code=201)
def admin_add_input_field(service_id: int, body: InputFieldCreate, admin_id: AdminID):
    if biller_repository.get_service_with_biller(service_id) is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    try:
        biller_service.add_service_input_field(service_id, **body.model_dump())
        write_audit(admin_id, "SERVICE_INPUT_FIELD_CREATED", "BILLER_SERVICE",
                    service_id, new_value=body.model_dump())
        return {"success": True}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
