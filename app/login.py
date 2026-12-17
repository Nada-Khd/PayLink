
import bcrypt
from sqlalchemy import text

from app.auth import create_access_token
from app.database import engine


def login_customer(phone, password):

    if not phone or not phone.strip() or not password:
        return {
            "success": False,
            "message": "Phone number or password is incorrect."
        }

    with engine.connect() as connection:

        user = connection.execute(
            text("""
                SELECT
                    id,
                    full_name,
                    phone,
                    password_hash,
                    status,
                    role,
                    verification_level
                FROM users
                WHERE phone = :phone
            """),
            {"phone": phone.strip()}
        ).mappings().first()

    if user is None:
        return {
            "success": False,
            "message": "Phone number or password is incorrect."
        }

    if user["role"] != "CUSTOMER":
        return {
            "success": False,
            "message": "This login is for customers only."
        }

    if user["status"] != "ACTIVE":
        return {
            "success": False,
            "message": "Your account is not active."
        }

    password_matches = bcrypt.checkpw(
        password.encode("utf-8"),
        user["password_hash"].encode("utf-8")
    )

    if not password_matches:
        return {
            "success": False,
            "message": "Phone number or password is incorrect."
        }

    access_token = create_access_token(user["id"])

    return {
        "success": True,
        "user_id": user["id"],
        "full_name": user["full_name"],
        "phone": user["phone"],
        "verification_level": user["verification_level"],
        "access_token": access_token,
        "token_type": "bearer",
        "message": "Login successful."
    }
