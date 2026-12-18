from sqlalchemy import text

from app.database import engine


def add_biller(code, name, protocol, base_url, timeout_seconds=5):
    query = text("""
        INSERT INTO dbo.billers (
            code,
            name,
            protocol,
            base_url,
            timeout_seconds,
            is_active
        )
        OUTPUT INSERTED.id
        VALUES (
            :code,
            :name,
            :protocol,
            :base_url,
            :timeout_seconds,
            1
        )
    """)

    with engine.begin() as connection:
        return connection.execute(
            query,
            {
                "code": code,
                "name": name,
                "protocol": protocol,
                "base_url": base_url,
                "timeout_seconds": timeout_seconds
            }
        ).scalar_one()


def get_all_billers():
    query = text("""
        SELECT
            id,
            code,
            name,
            protocol,
            base_url,
            timeout_seconds,
            is_active
        FROM dbo.billers
        ORDER BY id
    """)

    with engine.connect() as connection:
        rows = connection.execute(query).mappings().all()

    return [dict(row) for row in rows]


def get_biller_by_code(code):
    query = text("""
        SELECT
            id,
            code,
            name,
            protocol,
            base_url,
            timeout_seconds,
            is_active
        FROM dbo.billers
        WHERE code = :code
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {"code": code}
        ).mappings().first()

    return dict(row) if row else None


def update_biller(
    biller_id,
    name=None,
    base_url=None,
    timeout_seconds=None
):
    updates = []
    parameters = {"biller_id": biller_id}

    if name is not None:
        updates.append("name = :name")
        parameters["name"] = name

    if base_url is not None:
        updates.append("base_url = :base_url")
        parameters["base_url"] = base_url

    if timeout_seconds is not None:
        updates.append("timeout_seconds = :timeout_seconds")
        parameters["timeout_seconds"] = timeout_seconds

    if not updates:
        return False

    query = text(
        "UPDATE dbo.billers SET "
        + ", ".join(updates)
        + " WHERE id = :biller_id"
    )

    with engine.begin() as connection:
        result = connection.execute(query, parameters)

    return result.rowcount > 0


def disable_biller(biller_id):
    query = text("""
        UPDATE dbo.billers
        SET is_active = 0
        WHERE id = :biller_id
    """)

    with engine.begin() as connection:
        result = connection.execute(
            query,
            {"biller_id": biller_id}
        )

    return result.rowcount > 0


def add_biller_service(
    biller_id,
    code,
    name,
    min_amount,
    max_amount,
    fee_rule_id=None
):
    query = text("""
        INSERT INTO dbo.biller_services (
            biller_id,
            fee_rule_id,
            code,
            name,
            min_amount,
            max_amount,
            is_active
        )
        OUTPUT INSERTED.id
        VALUES (
            :biller_id,
            :fee_rule_id,
            :code,
            :name,
            :min_amount,
            :max_amount,
            1
        )
    """)

    with engine.begin() as connection:
        return connection.execute(
            query,
            {
                "biller_id": biller_id,
                "fee_rule_id": fee_rule_id,
                "code": code,
                "name": name,
                "min_amount": min_amount,
                "max_amount": max_amount
            }
        ).scalar_one()


def get_biller_services(biller_id):
    query = text("""
        SELECT
            id,
            biller_id,
            fee_rule_id,
            code,
            name,
            min_amount,
            max_amount,
            is_active
        FROM dbo.biller_services
        WHERE biller_id = :biller_id
        ORDER BY id
    """)

    with engine.connect() as connection:
        rows = connection.execute(
            query,
            {"biller_id": biller_id}
        ).mappings().all()

    return [dict(row) for row in rows]


def add_service_input_field(
    service_id,
    field_name,
    label,
    data_type="TEXT",
    is_required=True
):
    query = text("""
        INSERT INTO dbo.service_input_fields (
            service_id,
            field_name,
            label,
            data_type,
            is_required
        )
        VALUES (
            :service_id,
            :field_name,
            :label,
            :data_type,
            :is_required
        )
    """)

    with engine.begin() as connection:
        connection.execute(
            query,
            {
                "service_id": service_id,
                "field_name": field_name,
                "label": label,
                "data_type": data_type,
                "is_required": is_required
            }
        )

    return True


def get_service_input_fields(service_id):
    query = text("""
        SELECT
            id,
            service_id,
            field_name,
            label,
            data_type,
            is_required
        FROM dbo.service_input_fields
        WHERE service_id = :service_id
        ORDER BY id
    """)

    with engine.connect() as connection:
        rows = connection.execute(
            query,
            {"service_id": service_id}
        ).mappings().all()

    return [dict(row) for row in rows]

def get_biller_by_code_for_id(biller_id):
    query = text("""
        SELECT id, code, name, protocol, base_url,
               timeout_seconds, is_active
        FROM dbo.billers
        WHERE id = :biller_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {"biller_id": biller_id}
        ).mappings().first()

    return dict(row) if row else None


def update_biller_service(
    service_id,
    code=None,
    name=None,
    min_amount=None,
    max_amount=None,
    fee_rule_id=None
):
    updates = []
    params = {"service_id": service_id}
    for column, value in (
        ("code", code), ("name", name),
        ("min_amount", min_amount), ("max_amount", max_amount),
        ("fee_rule_id", fee_rule_id)
    ):
        if value is not None:
            updates.append(f"{column} = :{column}")
            params[column] = value
    if not updates:
        return False
    with engine.begin() as connection:
        result = connection.execute(
            text("UPDATE dbo.biller_services SET " + ", ".join(updates) +
                 " WHERE id = :service_id"),
            params
        )
    return result.rowcount > 0


def disable_biller_service(service_id):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE dbo.biller_services
                SET is_active = 0
                WHERE id = :service_id
            """),
            {"service_id": service_id}
        )
    return result.rowcount > 0


def get_service_catalog(service_id=None):
    query = """
        SELECT
            s.id AS service_id, s.biller_id, s.fee_rule_id,
            s.code AS service_code, s.name AS service_name,
            s.min_amount, s.max_amount, s.is_active AS service_is_active,
            b.code AS biller_code, b.name AS biller_name,
            b.protocol, b.base_url, b.is_active AS biller_is_active
        FROM dbo.biller_services s
        INNER JOIN dbo.billers b ON b.id = s.biller_id
    """
    params = {}
    if service_id is not None:
        query += " WHERE s.id = :service_id"
        params["service_id"] = service_id
    query += " ORDER BY b.name, s.name"
    with engine.connect() as connection:
        rows = connection.execute(text(query), params).mappings().all()
    return [dict(row) for row in rows]


def get_fee_rule_for_service(service_id):
    query = text("""
        SELECT
            fr.id, fr.fee_type, fr.fixed_amount, fr.percent_rate,
            fr.min_fee, fr.tier_limit, fr.tier_low_fee,
            fr.tier_high_fee, fr.promotional_fee,
            fr.starts_at, fr.ends_at, fr.is_active
        FROM dbo.biller_services s
        INNER JOIN dbo.fee_rules fr ON fr.id = s.fee_rule_id
        WHERE s.id = :service_id AND fr.is_active = 1
    """)
    with engine.connect() as connection:
        row = connection.execute(query, {"service_id": service_id}).mappings().first()
    return dict(row) if row else None


def get_service_with_biller(service_id):
    rows = get_service_catalog(service_id)
    return rows[0] if rows else None


def get_admin_user(actor_user_id):
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT id, role, status FROM dbo.users WHERE id = :id"),
            {"id": actor_user_id}
        ).mappings().first()
    return dict(row) if row else None



def get_or_create_fee_rule(
    name,
    fee_type,
    fixed_amount=None,
    percent_rate=None,
    min_fee=None
):
    with engine.begin() as connection:
        existing = connection.execute(
            text("SELECT id FROM dbo.fee_rules WHERE name = :name"),
            {"name": name}
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        return connection.execute(
            text("""
                INSERT INTO dbo.fee_rules (
                    name, fee_type, fixed_amount, percent_rate,
                    min_fee, is_active
                )
                OUTPUT INSERTED.id
                VALUES (
                    :name, :fee_type, :fixed_amount, :percent_rate,
                    :min_fee, 1
                )
            """),
            {
                "name": name,
                "fee_type": fee_type,
                "fixed_amount": fixed_amount,
                "percent_rate": percent_rate,
                "min_fee": min_fee
            }
        ).scalar_one()



def get_customer_user(user_id):
    with engine.connect() as connection:
        row = connection.execute(
            text("""
                SELECT id, role, status, blocked_until, block_reason
                FROM dbo.users
                WHERE id = :user_id
            """),
            {"user_id": user_id}
        ).mappings().first()
    return dict(row) if row else None



def expire_velocity_block(user_id):
    with engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE dbo.users
                SET status = 'ACTIVE',
                    blocked_until = NULL,
                    block_reason = NULL
                WHERE id = :user_id
                  AND status = 'BLOCKED'
                  AND block_reason = 'VELOCITY'
                  AND blocked_until IS NOT NULL
                  AND blocked_until <= SYSUTCDATETIME()
            """),
            {"user_id": user_id}
        )


def get_service_for_inquiry(service_id):
    """Return service details together with its biller and fee rule."""

    query = text("""
        SELECT
            s.id AS service_id,
            s.biller_id,
            s.fee_rule_id,
            s.code AS service_code,
            s.name AS service_name,
            s.min_amount,
            s.max_amount,
            s.is_active AS service_is_active,
            b.code AS biller_code,
            b.is_active AS biller_is_active,
            fr.name AS fee_rule_name
        FROM dbo.biller_services AS s
        INNER JOIN dbo.billers AS b
            ON b.id = s.biller_id
        LEFT JOIN dbo.fee_rules AS fr
            ON fr.id = s.fee_rule_id
        WHERE s.id = :service_id
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query,
            {"service_id": service_id}
        ).mappings().first()

    return dict(row) if row else None
