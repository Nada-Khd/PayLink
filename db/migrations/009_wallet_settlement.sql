SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET ARITHABORT ON;
SET NUMERIC_ROUNDABORT OFF;
GO

BEGIN TRANSACTION;

IF NOT EXISTS (
    SELECT 1
    FROM dbo.wallets
    WHERE wallet_type = 'PAYLINK_REVENUE'
      AND owner_user_id IS NULL
)
BEGIN
    INSERT INTO dbo.wallets (
        owner_user_id, wallet_type, account_code, currency
    )
    VALUES (
        NULL, 'PAYLINK_REVENUE', 'SYS_PAYLINK_REVENUE', 'EGP'
    );
END;

IF NOT EXISTS (
    SELECT 1
    FROM dbo.wallets
    WHERE wallet_type = 'BILLER_PAYABLE'
      AND owner_user_id IS NULL
)
BEGIN
    INSERT INTO dbo.wallets (
        owner_user_id, wallet_type, account_code, currency
    )
    VALUES (
        NULL, 'BILLER_PAYABLE', 'SYS_BILLER_PAYABLE', 'EGP'
    );
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = 'UX_ledger_payment_settlement'
      AND object_id = OBJECT_ID('dbo.ledger_entries')
)
BEGIN
    CREATE UNIQUE INDEX UX_ledger_payment_settlement
    ON dbo.ledger_entries (payment_id, entry_type)
    WHERE payment_id IS NOT NULL
      AND entry_type IN (
          'CHARGE',
          'BILLER_PAYABLE',
          'COMMISSION',
          'FEE_INCOME'
      );
END;

COMMIT TRANSACTION;
GO