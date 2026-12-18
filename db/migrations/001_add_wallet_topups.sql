SET XACT_ABORT ON;
GO

BEGIN TRANSACTION;

IF OBJECT_ID('dbo.wallet_topups', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.wallet_topups (
        id BIGINT IDENTITY PRIMARY KEY,
        wallet_id BIGINT NOT NULL,
        amount DECIMAL(12,2) NOT NULL,
        method VARCHAR(20) NOT NULL,
        reference VARCHAR(100) NOT NULL UNIQUE,
        idempotency_key VARCHAR(150) NOT NULL,
        agent_id BIGINT NULL,
        status VARCHAR(20) NOT NULL,
        created_at DATETIME2 NOT NULL
            DEFAULT SYSUTCDATETIME(),

        CONSTRAINT FK_topups_wallets
            FOREIGN KEY(wallet_id)
            REFERENCES dbo.wallets(id),

        CONSTRAINT FK_topups_agents
            FOREIGN KEY(agent_id)
            REFERENCES dbo.agents(id),

        CONSTRAINT UQ_topup_idempotency
            UNIQUE(wallet_id, idempotency_key),

        CHECK(amount > 0),

        CHECK(method IN ('CARD', 'AGENT_CASH')),

        CHECK(method <> 'AGENT_CASH'
              OR agent_id IS NOT NULL),

        CHECK(status IN ('COMPLETED'))
    );
END;

COMMIT TRANSACTION;
GO