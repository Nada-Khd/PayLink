# PayLink Architecture Evolution

## Phase 1

Phase 1 established the requirements, domain model, database design,

payment lifecycle and initial application foundation.

The original requirements and Mermaid diagrams are preserved in the

repository root.

## Phase 2

The application was implemented as a layered modular monolith using

FastAPI, Python and SQL Server.

The architecture separates:

- API routers: HTTP requests, authentication and validation.

- Domain services: business rules and payment orchestration.

- Repositories: persistent data access and transactional operations.

- Biller adapters: external protocol translation.

## Module Responsibilities

| Module | Responsibility |
|---|---|
| Accounts and Wallet | Registration, authentication, balances and financial ledger |
| Biller Catalog | Biller, service and input-field configuration |
| Payment Processing | Inquiries, idempotency and payment lifecycle |
| Biller Integration | Communication with external billers |
| Fees and Commissions | Configurable fees and agent commissions |
| Fraud Checks | Account blocking, daily limits and velocity checks |
| Notifications | SMS and push delivery |
| Reconciliation | Settlement comparison and discrepancy reporting |

## Architecture Evolution

Three independently running worker processes were introduced.

### Notifications Worker

Payment events are persisted with durable outbox tasks.

The worker claims pending tasks, dispatches payment events to observers,

sends SMS and push notifications, and records delivery results.

Leases, retry limits and duplicate protection support recovery after

worker interruptions.

Notification delivery failures do not reverse completed payments.

### Resolution Worker

Unknown payments retain their reserved funds.

The resolution worker queries biller status and recovers stale payments.

Funds are captured or released only when the corresponding outcome is

established.

This worker uses persisted payment and resolution information rather

than the notification outbox.

### Reconciliation Worker

The reconciliation worker polls a read-only settlement directory.

It validates settlement files, compares external records with internal

payments and persists reconciliation reports and discrepancies.

Settlement evidence can also support resolution of unknown payments.

## Data Ownership and Consistency

The API and workers share a SQL Server database.

Financial operations use controlled database transactions, locking,

constraints and ledger records.

External biller calls are not treated as part of one distributed

database transaction.

Idempotency and persisted payment states support safe recovery.

## Benefits

- Notification delivery is separated from the HTTP payment request.

- Background resolution can continue independently of customer requests.

- Reconciliation can run periodically.

- Workers can be restarted independently.

- External biller protocols remain isolated behind adapters.

## Trade-offs

- Shared database coupling remains.

- Polling introduces processing delays.

- SQL Server and the deployment host remain single points of failure.

- Independent workers do not constitute fully independent microservices.

- The required throughput target was not achieved in local testing.

## Runtime Architecture

See runtime-architecture.mmd in this directory.

The runtime diagram supplements rather than replaces the original

Phase 1 design diagrams.
