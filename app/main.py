from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.accounts_api import auth_router, wallet_router
from app.admin_api import admin_router
from app.auth import get_current_admin
from app.billers.callbacks import create_topupnet_callback_router
from app.billers.catalog_api import router as catalog_router
from app.billers.inquiry_api import router as inquiry_router
from app.database import engine
from app.payments.payment_api import router as payment_router
from app.payments.payment_service import handle_topupnet_callback
from app.reconciliation.router import create_reconciliation_router
from app.staff_auth import router as staff_router

app = FastAPI(title="PayLink")

app.include_router(auth_router)
app.include_router(wallet_router)
app.include_router(admin_router)
app.include_router(staff_router)
app.include_router(catalog_router)
app.include_router(inquiry_router)
app.include_router(payment_router)

app.include_router(
    create_topupnet_callback_router(
        handle_topupnet_callback
    )
)

app.include_router(
    create_reconciliation_router(
        authorize=get_current_admin
    )
)

static_directory = Path(__file__).resolve().parent / "static"

if static_directory.is_dir():
    app.mount(
        "/static",
        StaticFiles(directory=static_directory),
        name="static",
    )


@app.get("/")
def home():
    return {"message": "Welcome to PayLink"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/db-health")
def database_health():
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT 1"))

            if result.scalar() == 1:
                return {"database": "connected"}

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        ) from exc

    raise HTTPException(
        status_code=503,
        detail="Unexpected database response",
    )