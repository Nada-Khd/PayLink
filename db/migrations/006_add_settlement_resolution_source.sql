SET XACT_ABORT ON;

BEGIN TRANSACTION;

IF EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.payments')
      AND name = 'CK_payments_confirmed_biller_result'
)
BEGIN
    ALTER TABLE dbo.payments
    DROP CONSTRAINT CK_payments_confirmed_biller_result;
END;

ALTER TABLE dbo.payments
WITH CHECK ADD CONSTRAINT CK_payments_confirmed_biller_result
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
            'STATUS_QUERY',
            'SETTLEMENT'
        )
    )
);

COMMIT TRANSACTION;
GO