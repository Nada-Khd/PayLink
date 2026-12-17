import re
import uuid
from decimal import Decimal, InvalidOperation

import bcrypt
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import engine


def create_agent(
    full_name,
    phone,
    password,
    commission_rate,
    admin_id,
    shop_name=None,
    email=None
):
    """Create an agent account, agent record, and agent wallet."""

    if not full_name or not full_name.strip():
        raise ValueError("Full name is required.")

    if not phone or not phone.strip():
        raise ValueError("Phone number is required.")

    if not password or len(password) < 8:
        raise ValueError("Password must contain at least 8 characters.")

    if not admin_id:
        raise ValueError("An admin ID is required.")

    if email:
        email = email.strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Please enter a valid email address.")

    try:
        rate = Decimal(str(commission_rate))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("Invalid commission rate.") from error

    if not rate.is_finite() or rate < 0 or rate > 1:
        raise ValueError("Commission rate must be between 0 and 1.")

    password_hash = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")

    account_code = "AGT" + uuid.uuid4().hex[:16].upper()

    try:
        with engine.begin() as connection:

            admin = connection.execute(
                text("""
                    SELECT id
                    FROM dbo.users
                    WHERE id = :admin_id
                      AND role = 'ADMIN'
                      AND status = 'ACTIVE'
                """),
                {"admin_id": admin_id}
            ).first()

            if admin is None:
                raise ValueError("Only an active admin can create agents.")

            user_id = connection.execute(
                text("""
                    INSERT INTO dbo.users (
                        phone, email, password_hash, full_name, role
                    )
                    OUTPUT INSERTED.id
                    VALUES (
                        :phone, :email, :password_hash, :full_name, 'AGENT'
                    )
                """),
                {
                    "phone": phone.strip(),
                    "email": email if email else None,
                    "password_hash": password_hash,
                    "full_name": full_name.strip()
                }
            ).scalar_one()

            agent_id = connection.execute(
                text("""
                    INSERT INTO dbo.agents (
                        user_id, shop_name, commission_rate
                    )
                    OUTPUT INSERTED.id
                    VALUES (
                        :user_id, :shop_name, :commission_rate
                    )
                """),
                {
                    "user_id": user_id,
                    "shop_name": shop_name.strip() if shop_name else None,
                    "commission_rate": rate
                }
            ).scalar_one()

            connection.execute(
                text("""
                    INSERT INTO dbo.wallets (
                        owner_user_id, wallet_type, account_code
                    )
                    VALUES (
                        :user_id, 'AGENT', :account_code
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
            "agent_id": agent_id,
            "account_code": account_code,
            "commission_rate": rate,
            "message": "Agent created successfully."
        }

    except IntegrityError as error:
        raise ValueError(
            "Agent creation failed. The phone number or email may already exist."
        ) from error
