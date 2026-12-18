from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.accounts_api import serialize_data
from app.audit.audit_repository import get_payment_audit_entries, get_payment_history
from app.auth import get_current_customer
from app.payments import payment_repository, payment_service
from app.staff_auth import get_authenticated_agent_id, require_support

router = APIRouter(prefix='/api', tags=['Payments'])


class PaymentRequest(BaseModel):
    inquiry_id: int = Field(gt=0)
    idempotency_key: str = Field(min_length=1, max_length=150)


@router.post('/payments')
def pay_bill(body: PaymentRequest, customer: dict = Depends(get_current_customer),  # noqa: B008
             agent_token: str | None = Header(default=None, alias='X-Agent-Token')):
    agent_id = get_authenticated_agent_id(agent_token) if agent_token is not None else None
    result = payment_service.pay_inquiry(payer_user_id=customer['id'],
        inquiry_id=body.inquiry_id, idempotency_key=body.idempotency_key, agent_id=agent_id)
    if not result.get('success'):
        raise HTTPException(400, result.get('message', 'Payment could not be processed.'))
    return serialize_data(result)


@router.get('/payments/{payment_id}')
def customer_get_payment(payment_id: int, customer: dict = Depends(get_current_customer)):  # noqa: B008
    result = payment_service.get_payment(payment_id)
    if not result.get('success') or result['payment']['payer_user_id'] != customer['id']:
        raise HTTPException(404, 'Payment not found.')
    return serialize_data(result)


@router.get('/support/payments/{reference}')
def support_payment_search(reference: str, _support=Depends(require_support)):  # noqa: B008
    payment = payment_repository.get_payment_by_reference(reference)
    if payment is None:
        raise HTTPException(404, 'Payment not found.')
    return serialize_data({'success': True, 'payment': payment,
        'history': get_payment_history(payment['id']),
        'audit_entries': get_payment_audit_entries(payment['id'])})
