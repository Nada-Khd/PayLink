SET XACT_ABORT ON;
GO

BEGIN TRANSACTION;

IF OBJECT_ID('dbo.event_outbox', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.event_outbox (

        id BIGINT IDENTITY PRIMARY KEY,

        payment_event_id BIGINT NOT NULL,

        consumer VARCHAR(50) NOT NULL,

        status VARCHAR(20) NOT NULL
            DEFAULT 'PENDING',

        attempt_count INT NOT NULL
            DEFAULT 0,

        next_attempt_at DATETIME2 NOT NULL
            DEFAULT SYSUTCDATETIME(),

        locked_until DATETIME2 NULL,

        lock_token UNIQUEIDENTIFIER NULL,

        last_error NVARCHAR(1000) NULL,

        created_at DATETIME2 NOT NULL
            DEFAULT SYSUTCDATETIME(),

        processed_at DATETIME2 NULL,

        CONSTRAINT FK_outbox_payment_events
            FOREIGN KEY(payment_event_id)
            REFERENCES dbo.payment_events(id),

        CONSTRAINT UQ_outbox_event_consumer
            UNIQUE(payment_event_id, consumer),

        CONSTRAINT CK_outbox_status
            CHECK(status IN (
                'PENDING',
                'PROCESSING',
                'PROCESSED',
                'DEAD_LETTER'
            )),

        CONSTRAINT CK_outbox_attempt_count
            CHECK(attempt_count >= 0),

        CONSTRAINT CK_outbox_lock
            CHECK(
                (
                    status = 'PROCESSING'
                    AND locked_until IS NOT NULL
                    AND lock_token IS NOT NULL
                )
                OR
                (
                    status <> 'PROCESSING'
                    AND locked_until IS NULL
                    AND lock_token IS NULL
                )
            ),

        CONSTRAINT CK_outbox_processed_at
            CHECK(
                (
                    status = 'PROCESSED'
                    AND processed_at IS NOT NULL
                )
                OR
                (
                    status <> 'PROCESSED'
                    AND processed_at IS NULL
                )
            )
    );
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.event_outbox')
      AND name = 'IX_outbox_pending'
)
BEGIN
    CREATE INDEX IX_outbox_pending
    ON dbo.event_outbox(
        consumer,
        status,
        next_attempt_at,
        id
    );
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.event_outbox')
      AND name = 'IX_outbox_expired_locks'
)
BEGIN
    CREATE INDEX IX_outbox_expired_locks
    ON dbo.event_outbox(
        consumer,
        status,
        locked_until,
        id
    );
END;

COMMIT TRANSACTION;
GO