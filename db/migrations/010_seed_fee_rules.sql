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
    SELECT 1 FROM dbo.fee_rules
    WHERE name = 'ELECTRICITY'
)
BEGIN
    INSERT INTO dbo.fee_rules (
        name, fee_type, fixed_amount, is_active
    )
    VALUES ('ELECTRICITY', 'FIXED', 2.50, 1);
END;

IF NOT EXISTS (
    SELECT 1 FROM dbo.fee_rules
    WHERE name = 'WATER'
)
BEGIN
    INSERT INTO dbo.fee_rules (
        name, fee_type, fixed_amount, is_active
    )
    VALUES ('WATER', 'FIXED', 2.50, 1);
END;

IF NOT EXISTS (
    SELECT 1 FROM dbo.fee_rules
    WHERE name = 'MOBILE'
)
BEGIN
    INSERT INTO dbo.fee_rules (
        name, fee_type, percent_rate, min_fee, is_active
    )
    VALUES ('MOBILE', 'PERCENT', 0.0150, 1.00, 1);
END;

IF NOT EXISTS (
    SELECT 1 FROM dbo.fee_rules
    WHERE name = 'INTERNET'
)
BEGIN
    INSERT INTO dbo.fee_rules (
        name, fee_type, tier_limit,
        tier_low_fee, tier_high_fee, is_active
    )
    VALUES ('INTERNET', 'TIERED', 200.00, 2.00, 4.00, 1);
END;

COMMIT TRANSACTION;
GO