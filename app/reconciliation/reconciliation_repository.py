from datetime import date, timedelta

from sqlalchemy import text

from app.database import engine
from app.reconciliation.models import (
    PaymentRecord,
    ReconciliationReport,
)


def get_biller_payments(
    biller_id: int,
    report_date: date,
) -> list[PaymentRecord]:

    next_date = report_date + timedelta(days=1)

    query = text("""
        SELECT
            p.id AS payment_id,
            p.reference,
            p.amount,
            p.state
        FROM dbo.payments AS p
        INNER JOIN dbo.biller_services AS s
            ON s.id = p.service_id
        WHERE s.biller_id = :biller_id
          AND p.created_at >= :report_date
          AND p.created_at < :next_date
          AND p.state IN (
              'COMPLETED',
              'FAILED',
              'REFUNDED',
              'UNKNOWN',
              'SENT_TO_BILLER'
          )
          AND EXISTS (
              SELECT 1
              FROM dbo.payment_events AS e
              WHERE e.payment_id = p.id
                AND e.to_state = 'SENT_TO_BILLER'
          )
        ORDER BY p.id
    """)

    with engine.connect() as connection:

        rows = connection.execute(
            query,
            {
                "biller_id": biller_id,
                "report_date": report_date,
                "next_date": next_date,
            },
        ).mappings().all()

    return [
        PaymentRecord(
            payment_id=row["payment_id"],
            reference=row["reference"],
            amount=row["amount"],
            state=row["state"],
        )
        for row in rows
    ]


def get_report(
    biller_id: int,
    report_date: date,
) -> dict | None:

    query = text("""
        SELECT *
        FROM dbo.reconciliation_reports
        WHERE biller_id = :biller_id
          AND report_date = :report_date
    """)

    with engine.connect() as connection:

        row = connection.execute(
            query,
            {
                "biller_id": biller_id,
                "report_date": report_date,
            },
        ).mappings().first()

    return dict(row) if row is not None else None


def get_report_items(
    report_id: int,
) -> list[dict]:

    query = text("""
        SELECT *
        FROM dbo.reconciliation_items
        WHERE report_id = :report_id
        ORDER BY id
    """)

    with engine.connect() as connection:

        rows = connection.execute(
            query,
            {"report_id": report_id},
        ).mappings().all()

    return [dict(row) for row in rows]


def save_report(
    report: ReconciliationReport,
) -> dict:

    with engine.begin() as connection:

        biller_exists = connection.execute(
            text("""
                SELECT id
                FROM dbo.billers
                WHERE id = :biller_id
            """),
            {"biller_id": report.biller_id},
        ).scalar_one_or_none()

        if biller_exists is None:
            raise ValueError("Biller not found.")

        existing = connection.execute(
            text("""
                SELECT *
                FROM dbo.reconciliation_reports
                    WITH (UPDLOCK, HOLDLOCK)
                WHERE biller_id = :biller_id
                  AND report_date = :report_date
            """),
            {
                "biller_id": report.biller_id,
                "report_date": report.report_date,
            },
        ).mappings().first()

        if existing is not None:
            return {
                "success": True,
                "duplicate": True,
                "report": dict(existing),
            }

        report_id = connection.execute(
            text("""
                INSERT INTO dbo.reconciliation_reports (
                    biller_id,
                    report_date,
                    matched_count,
                    discrepancy_count
                )
                OUTPUT INSERTED.id
                VALUES (
                    :biller_id,
                    :report_date,
                    :matched_count,
                    :discrepancy_count
                )
            """),
            {
                "biller_id": report.biller_id,
                "report_date": report.report_date,
                "matched_count": report.matched_count,
                "discrepancy_count": report.discrepancy_count,
            },
        ).scalar_one()

        for item in report.items:

            payment = item.payment
            settlement = item.settlement

            if payment is not None:

                stored_payment = connection.execute(
                    text("""
                        SELECT
                            p.id,
                            p.reference,
                            p.amount
                        FROM dbo.payments AS p
                        INNER JOIN dbo.biller_services AS s
                            ON s.id = p.service_id
                        WHERE p.id = :payment_id
                          AND s.biller_id = :biller_id
                    """),
                    {
                        "payment_id": payment.payment_id,
                        "biller_id": report.biller_id,
                    },
                ).mappings().first()

                if stored_payment is None:
                    raise ValueError(
                        "Payment does not belong to the report biller."
                    )

                if (
                    stored_payment["reference"] != payment.reference
                    or stored_payment["amount"] != payment.amount
                ):
                    raise ValueError(
                        "Payment record does not match the database."
                    )

            connection.execute(
                text("""
                    INSERT INTO dbo.reconciliation_items (
                        report_id,
                        payment_id,
                        biller_reference,
                        biller_amount,
                        biller_status,
                        paylink_amount,
                        paylink_state,
                        result
                    )
                    VALUES (
                        :report_id,
                        :payment_id,
                        :biller_reference,
                        :biller_amount,
                        :biller_status,
                        :paylink_amount,
                        :paylink_state,
                        :result
                    )
                """),
                {
                    "report_id": report_id,
                    "payment_id": (
                        payment.payment_id
                        if payment is not None
                        else None
                    ),
                    "biller_reference": (
                        settlement.reference
                        if settlement is not None
                        else None
                    ),
                    "biller_amount": (
                        settlement.amount
                        if settlement is not None
                        else None
                    ),
                    "biller_status": (
                        settlement.status
                        if settlement is not None
                        else None
                    ),
                    "paylink_amount": (
                        payment.amount
                        if payment is not None
                        else None
                    ),
                    "paylink_state": (
                        payment.state
                        if payment is not None
                        else None
                    ),
                    "result": item.result,
                },
            )

        saved_report = connection.execute(
            text("""
                SELECT *
                FROM dbo.reconciliation_reports
                WHERE id = :report_id
            """),
            {"report_id": report_id},
        ).mappings().one()

        return {
            "success": True,
            "duplicate": False,
            "report": dict(saved_report),
        }