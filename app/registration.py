
import re
import uuid

import bcrypt
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import engine


def register_customer(full_name, phone, password, email=None):

    # Validate required fields
    if not full_name or not full_name.strip():
        raise ValueError("Full name is required.")

    if not phone or not phone.strip():
        raise ValueError("Phone number is required.")

    if not password or len(password) < 8:
        raise ValueError("Password must contain at least 8 characters.")

    if email:
        email = email.strip()

        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Please enter a valid email address.")

    # Hash password
    password_hash = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")

    # Generate wallet account code
    account_code = "CUS" + uuid.uuid4().hex[:16].upper()

    try:
        with engine.begin() as connection:

            # Create customer
            result = connection.execute(
                text("""
                    INSERT INTO users (
                        phone,
                        email,
                        password_hash,
                        full_name,
                        role
                    )
                    OUTPUT INSERTED.id
                    VALUES (
                        :phone,
                        :email,
                        :password_hash,
                        :full_name,
                        'CUSTOMER'
                    )
                """),
                {
                    "phone": phone.strip(),
                    "email": email if email else None,
                    "password_hash": password_hash,
                    "full_name": full_name.strip()
                }
            )

            user_id = result.scalar_one()

            # Create customer wallet
            connection.execute(
                text("""
                    INSERT INTO wallets (
                        owner_user_id,
                        wallet_type,
                        account_code
                    )
                    VALUES (
                        :user_id,
                        'CUSTOMER',
                        :account_code
                    )
                """),
                {
                    "user_id": user_id,
                    "account_code": account_code
                }
            )

        return {
            "success": True,
            "user_id": user_id,
            "message": "Customer registered successfully."
        }

    except IntegrityError as error:
        raise ValueError(
            "Registration failed. This phone number or email may already be registered."
        ) from error
