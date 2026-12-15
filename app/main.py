from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine
from app.reconciliation.router import create_reconciliation_router

app = FastAPI()

app.include_router(create_reconciliation_router())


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