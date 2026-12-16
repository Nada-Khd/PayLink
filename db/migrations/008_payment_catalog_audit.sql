/*
Run after db/install.sql and migrations 001-007.
Adds the PayLink revenue wallet and automatic audit records for all wallet
ledger movements. Safe to run more than once.
*/

SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET ARITHABORT ON;
SET NUMERIC_ROUNDABORT OFF;
GO

IF NOT EXISTS (
    SELECT 1 FROM dbo.wallets WHERE wallet_type = 'PAYLINK_REVENUE'
)
BEGIN
    INSERT INTO dbo.wallets (
        owner_user_id, wallet_type, account_code, currency
    )
    VALUES (NULL, 'PAYLINK_REVENUE', 'SYS_PAYLINK_REVENUE', 'EGP');
END;
GO

CREATE OR ALTER TRIGGER dbo.trg_ledger_entries_audit
ON dbo.ledger_entries
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.audit_logs (
        actor_user_id, action, entity_type, entity_id,
        payment_id, amount, reason, old_value, new_value, created_at
    )
    SELECT
        COALESCE(payments.payer_user_id, wallets.owner_user_id),
        'LEDGER_ENTRY_CREATED',
        'LEDGER_ENTRY',
        inserted.id,
        inserted.payment_id,
        CASE
            WHEN inserted.available_delta <> 0
                THEN inserted.available_delta
            ELSE inserted.held_delta
        END,
        inserted.description,
        NULL,
        (
            SELECT
                inserted.entry_type AS entry_type,
                inserted.available_delta AS available_delta,
                inserted.held_delta AS held_delta,
                inserted.wallet_id AS wallet_id
            FOR JSON PATH, WITHOUT_ARRAY_WRAPPER
        ),
        SYSUTCDATETIME()
    FROM inserted
    LEFT JOIN dbo.payments AS payments
        ON payments.id = inserted.payment_id
    LEFT JOIN dbo.wallets AS wallets
        ON wallets.id = inserted.wallet_id;
END;
GO