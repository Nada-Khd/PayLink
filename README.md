# PayLink

PayLink is a digital wallet and bill-payment backend developed for the Software Design and Architecture year-work project.

## Team

| Student | ID | Main responsibilities |
|---|---|---|
| Jumana Hany Mohamed | 20246039 | Accounts, Wallet, Fees, Fraud Checks |
| Nada AbdelHaliem | 20246114 | Biller Catalog, Biller Integration, Payment Processing |
| Nada Khaled Badri | 20246113 | Notifications, Reconciliation, Architecture Evolution, DevOps and CI/CD |

## Features

- Customer registration, authentication and wallet management.
- Wallet top-ups, fund reservation, capture and release.
- Configurable billers, services, fees and fraud rules.
- Bill inquiries and idempotent payment processing.
- ElectroCo REST v2 integration with signed requests and piaster conversion.
- AquaCo SOAP-style XML integration.
- TopUpNet asynchronous payments with authenticated callbacks.
- Durable SMS and push notifications.
- Unknown payment resolution and stale payment recovery.
- Settlement reconciliation and discrepancy reporting.
- Automated testing, CI/CD, local deployment and application rollback.

## Technology Stack

- Python 3.13
- FastAPI
- SQLAlchemy and pyodbc
- Microsoft SQL Server 2022
- Docker and Docker Compose
- Pytest, Coverage.py and Ruff
- GitHub Actions
- PowerShell deployment automation

## Architecture

PayLink uses a layered modular monolith with API, domain and repository layers.

The architecture evolved to include three independent worker processes:

- Notifications worker: processes durable transactional outbox events.
- Resolution worker: re-queries unknown payments and recovers stale payments.
- Reconciliation worker: processes settlement CSV files and persists reports.

The application uses a shared SQL Server database to maintain transactional consistency for financial operations.

## Design Patterns

| Pattern | Application |
|---|---|
| Adapter | Normalize different biller protocols |
| Factory | Discover and instantiate biller adapters |
| Strategy | Calculate configurable service fees |
| Chain of Responsibility | Execute fraud checks |
| Observer | Dispatch payment events to notification observers |
| Command | Encapsulate notification delivery and retry operations |

Payment state transitions are controlled by a transition table and validation guard.

## Quick Start

Prerequisites:

- Git
- Docker Desktop with Linux containers
- Docker Compose v2

From a fresh repository checkout, run:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and replace the placeholder values for:

- MSSQL_SA_PASSWORD
- PAYLINK_JWT_SECRET
- TOPUPNET_CALLBACK_SECRET

Use a strong SQL Server password and separate secrets.

Then start the application:

```powershell
docker compose up -d --build
```

The database initialization service applies the schema and migrations automatically.

See [DOCKER.md](DOCKER.md) for detailed instructions, testing, configuration and deployment precautions.

## Access the Application

With the default API port:

| Resource | URL |
|---|---|
| API | http://127.0.0.1:8000 |
| Swagger UI | http://127.0.0.1:8000/docs |
| OpenAPI specification | http://127.0.0.1:8000/openapi.json |
| API health | http://127.0.0.1:8000/health |
| Database health | http://127.0.0.1:8000/db-health |

## Repository Structure

```text
app/
  audit/
  billers/
  events/
  fraud/
  notifications/
  payments/
  reconciliation/
  static/
  testing/
db/
  migrations/
scripts/
tests/
  integration/
.github/
  workflows/
compose.yaml
compose.deploy.yaml
Dockerfile
requirements.txt
requirements-dev.txt
.env.example
```

Accounts, wallet management, authentication and fee calculation are implemented in the corresponding Python modules under `app/`.

## Testing and Quality

The integrated backend was validated using automated unit tests, SQL Server integration tests and mock biller services.

Verified local CI results:

- 676 passing pytest cases.
- 76.84% combined application coverage.
- Passing catalog, wallet, payment, notification repository and reconciliation repository integration suites.
- Automated evidence covering the eight required hard cases.
- Successful local deployment and simulated-failure rollback.

The CI coverage gate requires at least 70.01% combined application coverage.

The 100-payments-per-second performance target was tested but was not achieved in the local development environment.

Combined application coverage is not presented as a separately measured domain-only coverage result.

## CI/CD

The GitHub Actions workflow performs:

1. Dependency installation.
2. Linting and Python compilation checks.
3. Docker configuration validation.
4. Image building and test infrastructure startup.
5. Database initialization and API health checks.
6. Automated tests and coverage enforcement.
7. Test artifact collection and environment cleanup.

The deployment job is conditional on a successful push to `main` and the repository variable `PAYLINK_CD_ENABLED` being set to `true`.

It requires a configured self-hosted Windows runner and deployment secrets.

Local deployment and application-image rollback were tested successfully. End-to-end GitHub Actions workflow execution was successfully verified on `main` using commit `459aabc834e02d262fe8c5f0c2ede05c338e1ae1`.

GitHub Actions run: https://github.com/Nada-Khd/PayLink/actions/runs/50330669700

## Security and Financial Consistency

- JWT-based authentication and role checks.
- Password hashing.
- Authenticated biller callbacks.
- Decimal-based financial calculations.
- Database constraints and transactional locking.
- Idempotent payment requests.
- Ledger records and financial audit logging.
- Unknown payment outcomes retain reserved funds until a definitive result is available.

Mock billers and notification providers are intended for development and demonstration, not production use.

Never commit `.env`, deployment credentials or private secrets.

## Project Documentation

The repository includes the Phase 1 requirements and Mermaid design diagrams.

The Phase 2 documentation records the implemented architecture, design patterns, architecture decisions, testing evidence, deployment results and known limitations.

## Known Limitations

- The required performance target was not achieved.
- The deployment uses a single host and shared SQL Server database.
- Local rollback restores application images, not database migrations.
- Automatic deployment through GitHub Actions requires further end-to-end verification.
- External billers and notification providers are simulated for this academic project.
