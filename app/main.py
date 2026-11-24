from fastapi import FastAPI

from app.database import get_connection

app = FastAPI()

@app.get("/")
def home():
    return {"message": "Welcome to PayLink"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/db-health")
def database_health():
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        result = cursor.fetchone()

    return {"database": "connected"}

    if result == (1,):
        return {"database": "connected"}

    return {"database": "unexpected response"}