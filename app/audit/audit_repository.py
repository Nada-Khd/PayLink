import json

from sqlalchemy import text

from app.database import engine


def write_audit(actor_user_id, action, entity_type, entity_id, payment_id=None,
                amount=None, reason=None, old_value=None, new_value=None):
    with engine.begin() as connection:
        connection.execute(text('''
            INSERT INTO dbo.audit_logs
                (actor_user_id, action, entity_type, entity_id, payment_id,
                 amount, reason, old_value, new_value)
            VALUES (:actor, :action, :entity_type, :entity_id, :payment_id,
                    :amount, :reason, :old_value, :new_value)
        '''), {'actor': actor_user_id, 'action': action, 'entity_type': entity_type,
                   'entity_id': entity_id, 'payment_id': payment_id, 'amount': amount,
                   'reason': reason, 'old_value': json.dumps(old_value, default=str) if old_value is not None else None,
                   'new_value': json.dumps(new_value, default=str) if new_value is not None else None})


def get_payment_history(payment_id):
    with engine.connect() as connection:
        rows = connection.execute(text('''
            SELECT id, payment_id, from_state, to_state, reason, created_at
            FROM dbo.payment_events WHERE payment_id = :id
            ORDER BY created_at, id
        '''), {'id': payment_id}).mappings().all()
    return [dict(row) for row in rows]


def get_payment_audit_entries(payment_id):
    with engine.connect() as connection:
        rows = connection.execute(text('''
            SELECT * FROM dbo.audit_logs WHERE payment_id = :id
            ORDER BY created_at, id
        '''), {'id': payment_id}).mappings().all()
    return [dict(row) for row in rows]
