/* PayLink Phase 2 - SQL Server initial schema (18 tables)
   Create an empty database named PayLink in SSMS, select it, then run this script.
   Money: DECIMAL(12,2). Percentages: DECIMAL(6,4). Times: UTC DATETIME2.
   Wallet balances are calculated from ledger_entries; there is no wallets.balance.
*/

CREATE TABLE dbo.users (
 id BIGINT IDENTITY PRIMARY KEY, phone VARCHAR(20) NOT NULL UNIQUE,
 email VARCHAR(255) NULL, password_hash VARCHAR(255) NOT NULL,
 full_name NVARCHAR(150) NOT NULL,
 role VARCHAR(20) NOT NULL CHECK(role IN ('CUSTOMER','AGENT','ADMIN','SUPPORT')),
 verification_level VARCHAR(20) NOT NULL DEFAULT 'BASIC' CHECK(verification_level IN ('BASIC','VERIFIED')),
 language VARCHAR(5) NOT NULL DEFAULT 'EN' CHECK(language IN ('AR','EN')),
 status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','BLOCKED')),
 blocked_until DATETIME2 NULL, block_reason VARCHAR(30) NULL,
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE dbo.agents (
 id BIGINT IDENTITY PRIMARY KEY, user_id BIGINT NOT NULL UNIQUE,
 shop_name NVARCHAR(150) NULL, commission_rate DECIMAL(6,4) NOT NULL CHECK(commission_rate BETWEEN 0 AND 1),
 CONSTRAINT FK_agents_users FOREIGN KEY(user_id) REFERENCES dbo.users(id)
);
GO

CREATE TABLE dbo.fee_rules (
 id BIGINT IDENTITY PRIMARY KEY, name NVARCHAR(100) NOT NULL,
 fee_type VARCHAR(20) NOT NULL CHECK(fee_type IN ('FIXED','PERCENT','TIERED')),
 fixed_amount DECIMAL(12,2) NULL, percent_rate DECIMAL(6,4) NULL,
 min_fee DECIMAL(12,2) NULL, tier_limit DECIMAL(12,2) NULL,
 tier_low_fee DECIMAL(12,2) NULL, tier_high_fee DECIMAL(12,2) NULL,
 promotional_fee DECIMAL(12,2) NULL, starts_at DATETIME2 NULL, ends_at DATETIME2 NULL,
 is_active BIT NOT NULL DEFAULT 1,
 CHECK(ends_at IS NULL OR starts_at IS NULL OR ends_at > starts_at)
);
GO

CREATE TABLE dbo.billers (
 id BIGINT IDENTITY PRIMARY KEY, code VARCHAR(50) NOT NULL UNIQUE,
 name NVARCHAR(150) NOT NULL,
 protocol VARCHAR(30) NOT NULL CHECK(protocol IN ('REST_JSON','SOAP_XML','ASYNC_JSON','BATCH_FILE')),
 base_url VARCHAR(500) NOT NULL, timeout_seconds INT NOT NULL DEFAULT 10 CHECK(timeout_seconds > 0),
 is_active BIT NOT NULL DEFAULT 1
);
GO

CREATE TABLE dbo.biller_services (
 id BIGINT IDENTITY PRIMARY KEY, biller_id BIGINT NOT NULL, fee_rule_id BIGINT NULL,
 code VARCHAR(50) NOT NULL, name NVARCHAR(150) NOT NULL,
 min_amount DECIMAL(12,2) NOT NULL, max_amount DECIMAL(12,2) NOT NULL,
 is_active BIT NOT NULL DEFAULT 1,
 CONSTRAINT FK_services_billers FOREIGN KEY(biller_id) REFERENCES dbo.billers(id),
 CONSTRAINT FK_services_fees FOREIGN KEY(fee_rule_id) REFERENCES dbo.fee_rules(id),
 CONSTRAINT UQ_services_code UNIQUE(biller_id,code),
 CHECK(min_amount >= 0 AND max_amount >= min_amount)
);
GO

CREATE TABLE dbo.service_input_fields (
 id BIGINT IDENTITY PRIMARY KEY, service_id BIGINT NOT NULL,
 field_name VARCHAR(100) NOT NULL, label NVARCHAR(150) NOT NULL,
 data_type VARCHAR(30) NOT NULL, is_required BIT NOT NULL DEFAULT 1,
 CONSTRAINT FK_fields_services FOREIGN KEY(service_id) REFERENCES dbo.biller_services(id),
 CONSTRAINT UQ_fields_name UNIQUE(service_id,field_name)
);
GO

CREATE TABLE dbo.wallets (
 id BIGINT IDENTITY PRIMARY KEY, owner_user_id BIGINT NULL,
 wallet_type VARCHAR(30) NOT NULL CHECK(wallet_type IN ('CUSTOMER','AGENT','PAYLINK_REVENUE','BILLER_PAYABLE')),
 account_code VARCHAR(50) NOT NULL UNIQUE, currency CHAR(3) NOT NULL DEFAULT 'EGP',
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT FK_wallets_users FOREIGN KEY(owner_user_id) REFERENCES dbo.users(id),
 CHECK((wallet_type IN ('CUSTOMER','AGENT') AND owner_user_id IS NOT NULL)
    OR (wallet_type IN ('PAYLINK_REVENUE','BILLER_PAYABLE') AND owner_user_id IS NULL))
);
GO
CREATE UNIQUE INDEX UX_wallets_owner ON dbo.wallets(owner_user_id) WHERE owner_user_id IS NOT NULL;
GO

CREATE TABLE dbo.bill_inquiries (
 id BIGINT IDENTITY PRIMARY KEY, customer_id BIGINT NOT NULL, service_id BIGINT NOT NULL,
 input_values NVARCHAR(MAX) NOT NULL CHECK(ISJSON(input_values)=1),
 amount_due DECIMAL(12,2) NOT NULL, fee DECIMAL(12,2) NOT NULL, total DECIMAL(12,2) NOT NULL,
 status VARCHAR(20) NOT NULL CHECK(status IN ('OK','FAILED','EXPIRED')),
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(), expires_at DATETIME2 NOT NULL,
 CONSTRAINT FK_inquiries_users FOREIGN KEY(customer_id) REFERENCES dbo.users(id),
 CONSTRAINT FK_inquiries_services FOREIGN KEY(service_id) REFERENCES dbo.biller_services(id),
 CHECK(amount_due >= 0 AND fee >= 0 AND total = amount_due + fee),
 CHECK(expires_at > created_at)
);
GO

CREATE TABLE dbo.payments (
 id BIGINT IDENTITY PRIMARY KEY, reference VARCHAR(100) NOT NULL UNIQUE,
 idempotency_key VARCHAR(150) NOT NULL, idempotency_expires_at DATETIME2 NOT NULL,
 payer_user_id BIGINT NOT NULL, agent_id BIGINT NULL, wallet_id BIGINT NOT NULL,
 service_id BIGINT NOT NULL, inquiry_id BIGINT NULL,
 amount DECIMAL(12,2) NOT NULL, fee DECIMAL(12,2) NOT NULL,
 total DECIMAL(12,2) NOT NULL, commission DECIMAL(12,2) NOT NULL DEFAULT 0,
 state VARCHAR(30) NOT NULL CHECK(state IN
 ('INITIATED','FUNDS_HELD','SENT_TO_BILLER','COMPLETED','FAILED','UNKNOWN','REJECTED','REFUNDED')),
 failure_reason NVARCHAR(255) NULL, query_attempts INT NOT NULL DEFAULT 0,
 next_query_at DATETIME2 NULL, created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT UQ_payment_idempotency UNIQUE(payer_user_id,idempotency_key),
 CONSTRAINT FK_payments_users FOREIGN KEY(payer_user_id) REFERENCES dbo.users(id),
 CONSTRAINT FK_payments_agents FOREIGN KEY(agent_id) REFERENCES dbo.agents(id),
 CONSTRAINT FK_payments_wallets FOREIGN KEY(wallet_id) REFERENCES dbo.wallets(id),
 CONSTRAINT FK_payments_services FOREIGN KEY(service_id) REFERENCES dbo.biller_services(id),
 CONSTRAINT FK_payments_inquiries FOREIGN KEY(inquiry_id) REFERENCES dbo.bill_inquiries(id),
 CHECK(amount >= 0 AND fee >= 0 AND total = amount + fee AND commission >= 0),
 CHECK(query_attempts >= 0)
);
GO
CREATE UNIQUE INDEX UX_payments_inquiry ON dbo.payments(inquiry_id) WHERE inquiry_id IS NOT NULL;
GO

CREATE TABLE dbo.refund_requests (
 id BIGINT IDENTITY PRIMARY KEY, payment_id BIGINT NOT NULL,
 requested_by BIGINT NOT NULL, reviewed_by BIGINT NULL, amount DECIMAL(12,2) NOT NULL,
 reason NVARCHAR(255) NOT NULL, review_note NVARCHAR(255) NULL,
 status VARCHAR(30) NOT NULL CHECK(status IN ('PENDING_REVIEW','APPROVED','REJECTED')),
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(), reviewed_at DATETIME2 NULL,
 CONSTRAINT FK_refunds_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id),
 CONSTRAINT FK_refunds_requester FOREIGN KEY(requested_by) REFERENCES dbo.users(id),
 CONSTRAINT FK_refunds_reviewer FOREIGN KEY(reviewed_by) REFERENCES dbo.users(id),
 CHECK(amount > 0)
);
GO

CREATE TABLE dbo.payment_holds (
 id BIGINT IDENTITY PRIMARY KEY, payment_id BIGINT NOT NULL UNIQUE, wallet_id BIGINT NOT NULL,
 amount DECIMAL(12,2) NOT NULL, status VARCHAR(20) NOT NULL CHECK(status IN ('ACTIVE','RELEASED','CAPTURED')),
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(), released_at DATETIME2 NULL,
 CONSTRAINT FK_holds_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id),
 CONSTRAINT FK_holds_wallets FOREIGN KEY(wallet_id) REFERENCES dbo.wallets(id),
 CHECK(amount > 0)
);
GO

CREATE TABLE dbo.ledger_entries (
 id BIGINT IDENTITY PRIMARY KEY, wallet_id BIGINT NOT NULL, payment_id BIGINT NULL,
 refund_request_id BIGINT NULL,
 entry_type VARCHAR(30) NOT NULL CHECK(entry_type IN
 ('TOPUP','HOLD','RELEASE','CHARGE','BILLER_PAYABLE','FEE_INCOME','COMMISSION','REFUND')),
 available_delta DECIMAL(12,2) NOT NULL DEFAULT 0, held_delta DECIMAL(12,2) NOT NULL DEFAULT 0,
 description NVARCHAR(255) NULL, created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT FK_ledger_wallets FOREIGN KEY(wallet_id) REFERENCES dbo.wallets(id),
 CONSTRAINT FK_ledger_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id),
 CONSTRAINT FK_ledger_refunds FOREIGN KEY(refund_request_id) REFERENCES dbo.refund_requests(id)
);
GO

CREATE TABLE dbo.payment_events (
 id BIGINT IDENTITY PRIMARY KEY, payment_id BIGINT NOT NULL,
 from_state VARCHAR(30) NULL, to_state VARCHAR(30) NOT NULL,
 reason NVARCHAR(255) NULL, created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT FK_events_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id)
);
GO

CREATE TABLE dbo.biller_callbacks (
 id BIGINT IDENTITY PRIMARY KEY, payment_id BIGINT NULL, biller_id BIGINT NOT NULL,
 external_ref VARCHAR(150) NOT NULL, result VARCHAR(30) NOT NULL CHECK(result IN ('SUCCESS','FAILED')),
 payload NVARCHAR(MAX) NOT NULL CHECK(ISJSON(payload)=1), is_duplicate BIT NOT NULL DEFAULT 0,
 received_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT FK_callbacks_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id),
 CONSTRAINT FK_callbacks_billers FOREIGN KEY(biller_id) REFERENCES dbo.billers(id),
 CONSTRAINT UQ_callback_external UNIQUE(biller_id,external_ref)
);
GO

CREATE TABLE dbo.notifications (
 id BIGINT IDENTITY PRIMARY KEY, user_id BIGINT NOT NULL, payment_id BIGINT NULL,
 channel VARCHAR(20) NOT NULL CHECK(channel IN ('SMS','PUSH','EMAIL')),
 message NVARCHAR(MAX) NOT NULL, status VARCHAR(20) NOT NULL CHECK(status IN ('PENDING','SENT','UNDELIVERED')),
 retry_count INT NOT NULL DEFAULT 0 CHECK(retry_count >= 0),
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT FK_notifications_users FOREIGN KEY(user_id) REFERENCES dbo.users(id),
 CONSTRAINT FK_notifications_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id)
);
GO

CREATE TABLE dbo.reconciliation_reports (
 id BIGINT IDENTITY PRIMARY KEY, biller_id BIGINT NOT NULL, report_date DATE NOT NULL,
 matched_count INT NOT NULL DEFAULT 0, discrepancy_count INT NOT NULL DEFAULT 0,
 generated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT FK_reports_billers FOREIGN KEY(biller_id) REFERENCES dbo.billers(id),
 CONSTRAINT UQ_report_biller_date UNIQUE(biller_id,report_date),
 CHECK(matched_count >= 0 AND discrepancy_count >= 0)
);
GO

CREATE TABLE dbo.reconciliation_items (
 id BIGINT IDENTITY PRIMARY KEY, report_id BIGINT NOT NULL, payment_id BIGINT NULL,
 biller_reference VARCHAR(150) NULL, biller_amount DECIMAL(12,2) NULL,
 biller_status VARCHAR(30) NULL, paylink_amount DECIMAL(12,2) NULL,
 paylink_state VARCHAR(30) NULL,
 result VARCHAR(40) NOT NULL CHECK(result IN
 ('MATCHED','STATE_MISMATCH','MISSING_IN_PAYLINK','MISSING_IN_BILLER')),
 CONSTRAINT FK_items_reports FOREIGN KEY(report_id) REFERENCES dbo.reconciliation_reports(id),
 CONSTRAINT FK_items_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id)
);
GO

CREATE TABLE dbo.audit_logs (
 id BIGINT IDENTITY PRIMARY KEY, actor_user_id BIGINT NULL, action VARCHAR(100) NOT NULL,
 entity_type VARCHAR(50) NOT NULL, entity_id BIGINT NOT NULL, payment_id BIGINT NULL,
 amount DECIMAL(12,2) NULL, reason NVARCHAR(255) NULL,
 old_value NVARCHAR(MAX) NULL, new_value NVARCHAR(MAX) NULL,
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
 CONSTRAINT FK_audit_users FOREIGN KEY(actor_user_id) REFERENCES dbo.users(id),
 CONSTRAINT FK_audit_payments FOREIGN KEY(payment_id) REFERENCES dbo.payments(id)
);
GO

/* Helpful indexes */
CREATE INDEX IX_payments_payer_created ON dbo.payments(payer_user_id,created_at);
CREATE INDEX IX_payments_state_next_query ON dbo.payments(state,next_query_at);
CREATE INDEX IX_ledger_wallet_created ON dbo.ledger_entries(wallet_id,created_at);
CREATE INDEX IX_notifications_status_created ON dbo.notifications(status,created_at);
CREATE INDEX IX_callbacks_payment ON dbo.biller_callbacks(payment_id);
CREATE INDEX IX_items_report ON dbo.reconciliation_items(report_id);
CREATE INDEX IX_audit_payment_created ON dbo.audit_logs(payment_id,created_at);
GO
