import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from app.auth import JWT_ALGORITHM, JWT_SECRET, create_access_token, security
from app.database import engine

router = APIRouter(prefix='/auth', tags=['Staff authentication'])


class StaffLogin(BaseModel):
    phone: str
    password: str


@router.post('/staff/login')
def login_staff(body: StaffLogin):
    with engine.connect() as connection:
        user = connection.execute(text('''
            SELECT id, role, status, password_hash FROM dbo.users WHERE phone = :phone
        '''), {'phone': body.phone.strip()}).mappings().first()
    valid = False
    if user and user['role'] in {'AGENT', 'SUPPORT', 'ADMIN'} and user['status'] == 'ACTIVE':
        try:
            valid = bcrypt.checkpw(body.password.encode(), user['password_hash'].encode())
        except ValueError:
            valid = False
    if not valid:
        raise HTTPException(401, 'Invalid staff credentials.')
    return {'success': True, 'user_id': user['id'], 'role': user['role'],
            'access_token': create_access_token(user['id']), 'token_type': 'bearer'}


def authenticate_staff(token, roles):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM],
                             options={'require': ['sub', 'exp']})
        user_id = int(payload['sub'])
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError) as error:
        raise HTTPException(401, 'Invalid or expired access token.') from error
    with engine.connect() as connection:
        user = connection.execute(text('''
            SELECT id, role, status FROM dbo.users WHERE id = :id
        '''), {'id': user_id}).mappings().first()
    if not user or user['status'] != 'ACTIVE' or user['role'] not in roles:
        raise HTTPException(403, 'Staff access denied.')
    return dict(user)


def require_support(credentials=Depends(security)):  # noqa: B008
    if credentials is None:
        raise HTTPException(401, 'Authentication required.')
    return authenticate_staff(credentials.credentials, {'ADMIN', 'SUPPORT'})


def get_authenticated_agent_id(token):
    user = authenticate_staff(token, {'AGENT'})
    with engine.connect() as connection:
        agent_id = connection.execute(text('''
            SELECT a.id FROM dbo.agents a JOIN dbo.wallets w
                ON w.owner_user_id = a.user_id AND w.wallet_type = 'AGENT'
            JOIN dbo.users u ON u.id = a.user_id
            WHERE a.user_id = :id AND u.role = 'AGENT' AND u.status = 'ACTIVE'
        '''), {'id': user['id']}).scalar_one_or_none()
    if agent_id is None:
        raise HTTPException(403, 'Agent wallet required.')
    return agent_id
