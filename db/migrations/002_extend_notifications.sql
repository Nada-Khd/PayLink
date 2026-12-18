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

-- 1. Associate notifications with payment events.

IF COL_LENGTH(
    'dbo.notifications',
    'payment_event_id'
) IS NULL
BEGIN
    ALTER TABLE dbo.notifications
    ADD payment_event_id BIGINT NULL;
END;
GO

-- 2. Allow unknown retry counts.

IF EXISTS (
    SELECT 1
    FROM sys.columns
    WHERE object_id = OBJECT_ID('dbo.notifications')
      AND name = 'retry_count'
      AND is_nullable = 0
)
BEGIN
    ALTER TABLE dbo.notifications
    ALTER COLUMN retry_count INT NULL;
END;
GO

-- 3. Provide a unique referenced key containing
-- both the event ID and its associated payment ID.

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.payment_events')
      AND name = 'UX_payment_events_id_payment'
)
BEGIN
    CREATE UNIQUE INDEX UX_payment_events_id_payment
    ON dbo.payment_events(id, payment_id);
END;
GO

-- 4. Ensure event-linked notifications have a payment ID.

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.notifications')
      AND name = 'CK_notifications_event_payment'
)
BEGIN
    ALTER TABLE dbo.notifications
    ADD CONSTRAINT CK_notifications_event_payment
    CHECK (
        payment_event_id IS NULL
        OR payment_id IS NOT NULL
    );
END;
GO

-- 5. Ensure the event belongs to the associated payment.

IF NOT EXISTS (
    SELECT 1
    FROM sys.foreign_keys
    WHERE parent_object_id = OBJECT_ID('dbo.notifications')
      AND name = 'FK_notifications_payment_events'
)
BEGIN
    ALTER TABLE dbo.notifications
    ADD CONSTRAINT FK_notifications_payment_events
    FOREIGN KEY(payment_event_id, payment_id)
    REFERENCES dbo.payment_events(id, payment_id);
END;
GO

-- 6. Prevent duplicate notification records.

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.notifications')
      AND name = 'UX_notifications_event_user_channel'
)
BEGIN
    CREATE UNIQUE INDEX UX_notifications_event_user_channel
    ON dbo.notifications(
        payment_event_id,
        user_id,
        channel
    )
    WHERE payment_event_id IS NOT NULL;
END;
GO

COMMIT TRANSACTION;
GO