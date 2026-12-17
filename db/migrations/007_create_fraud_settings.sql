SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
GO

BEGIN TRANSACTION;

IF OBJECT_ID('dbo.fraud_settings', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.fraud_settings (
        id INT IDENTITY(1,1) PRIMARY KEY,
        basic_daily_limit DECIMAL(12,2) NOT NULL,
        verified_daily_limit DECIMAL(12,2) NOT NULL,
        velocity_max_payments INT NOT NULL,
        velocity_window_seconds INT NOT NULL,
        block_duration_minutes INT NOT NULL,
        updated_at DATETIME2 NOT NULL
            CONSTRAINT DF_fraud_settings_updated_at
            DEFAULT SYSUTCDATETIME(),

        CONSTRAINT CK_fraud_settings_limits
            CHECK (
                basic_daily_limit > 0
                AND verified_daily_limit > 0
                AND velocity_max_payments > 0
                AND velocity_window_seconds > 0
                AND block_duration_minutes > 0
            )
    );
END;
GO

IF NOT EXISTS (
    SELECT 1 FROM dbo.fraud_settings
)
BEGIN
    INSERT INTO dbo.fraud_settings (
        basic_daily_limit,
        verified_daily_limit,
        velocity_max_payments,
        velocity_window_seconds,
        block_duration_minutes
    )
    VALUES (
        5000.00,
        30000.00,
        5,
        60,
        10
    );
END;
GO

COMMIT TRANSACTION;
GO
