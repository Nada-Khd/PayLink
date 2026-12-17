import bcrypt
from sqlalchemy import text

from app.auth import create_access_token
from app.database import engine


def login_admin(phone, password):
    if not phone or not phone.strip() or not password:
        return {
            "success": False,
            "message": "Phone number or password is incorrect."
        }

    with engine.connect() as connection:
        user = connection.execute(
            text("""
                SELECT id, full_name, phone, password_hash, status, role
                FROM dbo.users
                WHERE phone = :phone
            """),
            {"phone": phone.strip()}
        ).mappings().first()

    if user is None or user["role"] != "ADMIN":
        return {
            "success": False,
            "message": "Phone number or password is incorrect."
        }

    if user["status"] != "ACTIVE":
        return {
            "success": False,
            "message": "Administrator account is not active."
        }

    if not bcrypt.checkpw(
        password.encode("utf-8"),
        user["password_hash"].encode("utf-8")
    ):
        return {
            "success": False,
            "message": "Phone number or password is incorrect."
        }

    return {
        "success": True,
        "user_id": user["id"],
        "full_name": user["full_name"],
        "phone": user["phone"],
        "access_token": create_access_token(user["id"]),
        "token_type": "bearer",
        "message": "Administrator login successful."
    }
