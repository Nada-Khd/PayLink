SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET NUMERIC_ROUNDABORT OFF;
GO

BEGIN TRANSACTION;

IF COL_LENGTH(
    'dbo.payments',
    'confirmed_biller_result'
) IS NULL
BEGIN
    ALTER TABLE dbo.payments
    ADD confirmed_biller_result VARCHAR(20) NULL;
END;
GO

IF COL_LENGTH(
    'dbo.payments',
    'biller_result_confirmed_at'
) IS NULL
BEGIN
    ALTER TABLE dbo.payments
    ADD biller_result_confirmed_at DATETIME2 NULL;
END;
GO

IF COL_LENGTH(
    'dbo.payments',
    'biller_result_source'
) IS NULL
BEGIN
    ALTER TABLE dbo.payments
    ADD biller_result_source VARCHAR(30) NULL;
END;
GO

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.payments')
      AND name = 'CK_payments_confirmed_biller_result'
)
BEGIN
    ALTER TABLE dbo.payments
    WITH CHECK ADD CONSTRAINT
        CK_payments_confirmed_biller_result
    CHECK (
        (
            confirmed_biller_result IS NULL
            AND biller_result_confirmed_at IS NULL
            AND biller_result_source IS NULL
        )
        OR
        (
            confirmed_biller_result IS NOT NULL
            AND confirmed_biller_result IN (
                'SUCCESS',
                'FAILED'
            )
            AND biller_result_confirmed_at IS NOT NULL
            AND biller_result_source IS NOT NULL
            AND biller_result_source IN (
                'PAYMENT_RESPONSE',
                'CALLBACK',
                'STATUS_QUERY'
            )
        )
    );
END;
GO

ALTER TABLE dbo.payments
WITH CHECK CHECK CONSTRAINT
    CK_payments_confirmed_biller_result;
GO

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.payments')
      AND name = 'IX_payments_resolution'
)
BEGIN
    CREATE INDEX IX_payments_resolution
    ON dbo.payments (
        state,
        confirmed_biller_result,
        biller_result_confirmed_at
    );
END;
GO

COMMIT TRANSACTION;
GO