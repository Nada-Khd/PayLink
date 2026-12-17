
from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.accounts_api import auth_router, wallet_router
from app.admin_api import admin_router
from app.billers.inquiry_api import router as inquiry_router
from app.database import engine
from app.staff_auth import router as staff_router

app = FastAPI()
app.include_router(auth_router)
app.include_router(wallet_router)
app.include_router(admin_router)
app.include_router(staff_router)
app.include_router(inquiry_router)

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
