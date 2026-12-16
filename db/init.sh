#!/bin/bash
set -euo pipefail

export SQLCMDPASSWORD="$MSSQL_SA_PASSWORD"

sqlcmd="/opt/mssql-tools18/bin/sqlcmd"

echo "Checking PayLink database..."

"$sqlcmd" -S db -U sa -C -b -d master -Q "
IF DB_ID('PayLink') IS NULL
    CREATE DATABASE PayLink;
"

table_count=$("$sqlcmd" -S db -U sa -C -b \
    -d PayLink -h -1 -W \
    -Q "SET NOCOUNT ON; SELECT COUNT(*) FROM sys.tables;" \
    | tr -d '[:space:]')

if [ "$table_count" = "0" ]; then
    echo "Initializing PayLink schema..."

    "$sqlcmd" -S db -U sa -C -b \
        -d PayLink -i /db/install.sql

elif [ "$table_count" = "18" ]; then
    echo "PayLink contains the original schema."

elif [ "$table_count" = "19" ]; then
    echo "PayLink contains the notification schema."

elif [ "$table_count" = "20" ]; then
    echo "PayLink contains the outbox schema."

elif [ "$table_count" = "21" ]; then
    echo "PayLink contains the integrated schema."

else
    echo "Unexpected table count: $table_count"
    echo "Manual database inspection required."
    exit 1
fi

echo "Applying database migration 001..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/001_add_wallet_topups.sql

echo "Applying database migration 002..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/002_extend_notifications.sql

echo "Applying database migration 003..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/003_create_event_outbox.sql

echo "Applying database migration 004..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/004_extend_reconciliation.sql

echo "Applying database migration 005..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/005_add_payment_resolution.sql

echo "Applying database migration 006..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/006_add_settlement_resolution_source.sql

echo "Applying database migration 007..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/007_create_fraud_settings.sql

echo "Applying database migration 008..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/008_payment_catalog_audit.sql

echo "Applying database migration 009..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/009_wallet_settlement.sql

echo "Applying database migration 010..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/010_seed_fee_rules.sql

echo "Applying database migration 011..."

"$sqlcmd" -S db -U sa -C -b \
    -d PayLink \
    -i /db/migrations/011_seed_biller_catalog.sql

echo "Applying database migration 012..."

"$sqlcmd" -S db -U sa -C -b -d PayLink -i /db/migrations/012_seed_topup_amount.sql

echo "Verifying database schema..."

"$sqlcmd" -S db -U sa -C -b -d PayLink -Q "
IF OBJECT_ID('dbo.wallet_topups', 'U') IS NULL
    THROW 50001, 'wallet_topups table is missing.', 1;

IF (SELECT COUNT(*) FROM sys.tables) <> 21
    THROW 50002, 'Schema initialization incomplete.', 1;

IF COL_LENGTH(
    'dbo.notifications',
    'payment_event_id'
) IS NULL
    THROW 50003, 'Notification event column is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.notifications')
      AND name = 'UX_notifications_event_user_channel'
      AND is_unique = 1
      AND is_disabled = 0
)
    THROW 50004, 'Notification unique index is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.notifications')
      AND name = 'FK_notifications_payment_events'
      AND is_disabled = 0
      AND is_not_trusted = 0
)
    THROW 50005, 'Notification event foreign key is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.columns
    WHERE object_id = OBJECT_ID('dbo.notifications')
      AND name = 'retry_count'
      AND is_nullable = 1
)
    THROW 50006, 'Notification retry count is incompatible.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.notifications')
      AND name = 'CK_notifications_event_payment'
      AND is_disabled = 0
      AND is_not_trusted = 0
)
    THROW 50007, 'Notification event constraint is missing.', 1;

IF OBJECT_ID('dbo.event_outbox', 'U') IS NULL
    THROW 50008, 'Event outbox table is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.event_outbox')
      AND name = 'FK_outbox_payment_events'
      AND is_disabled = 0
      AND is_not_trusted = 0
)
    THROW 50009, 'Outbox foreign key is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.event_outbox')
      AND name = 'UQ_outbox_event_consumer'
      AND is_unique = 1
      AND is_disabled = 0
)
    THROW 50010, 'Outbox unique constraint is missing.', 1;

IF (
    SELECT COUNT(*)
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.event_outbox')
      AND name IN (
          'CK_outbox_status',
          'CK_outbox_attempt_count',
          'CK_outbox_lock',
          'CK_outbox_processed_at'
      )
      AND is_disabled = 0
      AND is_not_trusted = 0
) <> 4
    THROW 50011, 'Outbox check constraints are missing.', 1;

IF (
    SELECT COUNT(*)
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.event_outbox')
      AND name IN (
          'IX_outbox_pending',
          'IX_outbox_expired_locks'
      )
      AND is_disabled = 0
) <> 2
    THROW 50012, 'Outbox processing indexes are missing.', 1;

IF OBJECT_ID('dbo.reconciliation_reports', 'U') IS NULL
    THROW 50013, 'Reconciliation reports table is missing.', 1;

IF OBJECT_ID('dbo.reconciliation_items', 'U') IS NULL
    THROW 50014, 'Reconciliation items table is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id =
        OBJECT_ID('dbo.reconciliation_items')
      AND name = 'CK_reconciliation_items_result'
      AND definition LIKE '%AMOUNT_MISMATCH%'
      AND definition LIKE '%STATE_MISMATCH%'
      AND definition LIKE '%MATCHED%'
      AND definition LIKE '%MISSING_IN_PAYLINK%'
      AND definition LIKE '%MISSING_IN_BILLER%'
      AND is_disabled = 0
      AND is_not_trusted = 0
)
    THROW 50015, 'Reconciliation result constraint is incompatible.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id =
        OBJECT_ID('dbo.reconciliation_reports')
      AND name = 'UQ_report_biller_date'
      AND is_unique = 1
      AND is_disabled = 0
)
    THROW 50016, 'Reconciliation report unique constraint is missing.', 1;

IF (
    SELECT COUNT(*)
    FROM sys.columns
    WHERE object_id = OBJECT_ID('dbo.payments')
      AND name IN (
          'confirmed_biller_result',
          'biller_result_confirmed_at',
          'biller_result_source'
      )
      AND is_nullable = 1
) <> 3
    THROW 50017, 'Payment resolution columns are missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.payments')
      AND name = 'CK_payments_confirmed_biller_result'
      AND definition LIKE '%SETTLEMENT%'
      AND is_disabled = 0
      AND is_not_trusted = 0
)
    THROW 50018, 'Payment resolution constraint is incompatible.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.payments')
      AND name = 'IX_payments_resolution'
      AND is_disabled = 0
)
    THROW 50019, 'Payment resolution index is missing.', 1;

IF OBJECT_ID('dbo.fraud_settings', 'U') IS NULL
    THROW 50020, 'Fraud settings table is missing.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.fraud_settings
)
    THROW 50021, 'Fraud settings are missing.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.wallets
    WHERE wallet_type = 'PAYLINK_REVENUE'
      AND owner_user_id IS NULL
)
    THROW 50022, 'Revenue wallet is missing.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.wallets
    WHERE wallet_type = 'BILLER_PAYABLE'
      AND owner_user_id IS NULL
)
    THROW 50023, 'Biller payable wallet is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.triggers
    WHERE name = 'trg_ledger_entries_audit'
      AND parent_id = OBJECT_ID('dbo.ledger_entries')
      AND is_disabled = 0
)
    THROW 50024, 'Ledger audit trigger is missing.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.ledger_entries')
      AND name = 'UX_ledger_payment_settlement'
      AND is_unique = 1
      AND is_disabled = 0
)
    THROW 50025, 'Settlement unique index is missing.', 1;

IF (SELECT COUNT(DISTINCT name) FROM dbo.fee_rules
    WHERE name IN ('ELECTRICITY', 'WATER', 'MOBILE', 'INTERNET')) <> 4
    THROW 50026, 'Default fee rules are missing.', 1;
"

echo "PayLink database is ready."
