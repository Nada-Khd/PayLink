SET XACT_ABORT ON;
GO

BEGIN TRANSACTION;

DECLARE @constraint_name SYSNAME;
DECLARE @sql NVARCHAR(MAX);

SELECT @constraint_name = name
FROM sys.check_constraints
WHERE parent_object_id =
    OBJECT_ID('dbo.reconciliation_items')
    AND definition LIKE '%STATE_MISMATCH%'
    AND definition LIKE '%MISSING_IN_PAYLINK%'
    AND definition LIKE '%MISSING_IN_BILLER%'
    AND definition NOT LIKE '%AMOUNT_MISMATCH%';

IF @constraint_name IS NOT NULL
BEGIN
    SET @sql =
        N'ALTER TABLE dbo.reconciliation_items DROP CONSTRAINT '
        + QUOTENAME(@constraint_name);

    EXEC sys.sp_executesql @sql;
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id =
        OBJECT_ID('dbo.reconciliation_items')
        AND name = 'CK_reconciliation_items_result'
)
BEGIN
    ALTER TABLE dbo.reconciliation_items
    WITH CHECK ADD CONSTRAINT CK_reconciliation_items_result
    CHECK(result IN (
        'MATCHED',
        'STATE_MISMATCH',
        'AMOUNT_MISMATCH',
        'MISSING_IN_PAYLINK',
        'MISSING_IN_BILLER'
    ));
END;

ALTER TABLE dbo.reconciliation_items
WITH CHECK CHECK CONSTRAINT CK_reconciliation_items_result;

COMMIT TRANSACTION;
GO