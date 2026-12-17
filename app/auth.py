import os
from datetime import UTC, datetime, timedelta

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text

from app.database import engine

load_dotenv()

JWT_SECRET = os.getenv("PAYLINK_JWT_SECRET")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

if not JWT_SECRET:
    raise RuntimeError("PAYLINK_JWT_SECRET is missing from .env")


security = HTTPBearer(auto_error=False)


def create_access_token(user_id):
    now = datetime.now(UTC)

    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(
            minutes=ACCESS_TOKEN_EXPIRE_MINUTES
        ),
    }

    return jwt.encode(
        payload,
        JWT_SECRET,
        algorithm=JWT_ALGORITHM
    )


def get_current_customer(
    credentials: HTTPAuthorizationCredentials | None = Depends(security)  # noqa: B008
):
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials

    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )

        user_id = int(payload["sub"])

    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    with engine.connect() as connection:
        user = connection.execute(
            text("""
                SELECT id, full_name, phone, role,
                       status, verification_level
                FROM users
                WHERE id = :user_id
            """),
            {"user_id": user_id}
        ).mappings().first()

    if (
        user is None
        or user["role"] != "CUSTOMER"
        or user["status"] != "ACTIVE"
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Customer account is unavailable.",
        )

    return dict(user)

def get_current_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(security)  # noqa: B008
):
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        admin_id = int(payload["sub"])

    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    with engine.connect() as connection:
        admin = connection.execute(
            text("""
                SELECT id, full_name, phone, role, status
                FROM dbo.users
                WHERE id = :admin_id
            """),
            {"admin_id": admin_id}
        ).mappings().first()

    if (
        admin is None
        or admin["role"] != "ADMIN"
        or admin["status"] != "ACTIVE"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )

    return dict(admin)
