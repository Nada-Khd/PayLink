
from sqlalchemy import text

from app.database import engine


def upgrade_customer_to_verified(customer_id, admin_id, reason):
    """
    Upgrade a BASIC customer to VERIFIED.
    Only an ADMIN can approve the upgrade.
    The change and audit record are saved together.
    """

    if not customer_id or not admin_id:
        raise ValueError("Customer ID and admin ID are required.")

    if not reason or not reason.strip():
        raise ValueError("An upgrade reason is required.")

    with engine.begin() as connection:

        # 1. Check that the acting user is an active ADMIN.
        admin = connection.execute(
            text("""
                SELECT id
                FROM users
                WHERE id = :admin_id
                  AND role = 'ADMIN'
                  AND status = 'ACTIVE'
            """),
            {"admin_id": admin_id}
        ).first()

        if admin is None:
            raise ValueError("Only an active admin can verify customers.")

        # 2. Lock and check the target customer.
        customer = connection.execute(
            text("""
                SELECT id, verification_level
                FROM users WITH (UPDLOCK, HOLDLOCK)
                WHERE id = :customer_id
                  AND role = 'CUSTOMER'
            """),
            {"customer_id": customer_id}
        ).mappings().first()

        if customer is None:
            raise ValueError("Customer account was not found.")

        if customer["verification_level"] == "VERIFIED":
            return {
                "success": True,
                "message": "Customer is already verified."
            }

        # 3. Upgrade the customer.
        connection.execute(
            text("""
                UPDATE users
                SET verification_level = 'VERIFIED'
                WHERE id = :customer_id
            """),
            {"customer_id": customer_id}
        )

        # 4. Record the upgrade in the audit log.
        connection.execute(
            text("""
                INSERT INTO audit_logs (
                    actor_user_id,
                    action,
                    entity_type,
                    entity_id,
                    reason,
                    old_value,
                    new_value
                )
                VALUES (
                    :admin_id,
                    'CUSTOMER_VERIFIED',
                    'USER',
                    :customer_id,
                    :reason,
                    'BASIC',
                    'VERIFIED'
                )
            """),
            {
                "admin_id": admin_id,
                "customer_id": customer_id,
                "reason": reason.strip()
            }
        )

    return {
        "success": True,
        "customer_id": customer_id,
        "verification_level": "VERIFIED",
        "message": "Customer upgraded successfully."
    }
