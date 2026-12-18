# PayLink Docker and Deployment Guide

## 1. Prerequisites

- Docker Desktop running Linux containers.

- Docker Compose v2.

- Git.

- PowerShell for Windows deployment commands.

- Sufficient memory and disk space for SQL Server and the application containers.

Run commands from the repository root.

## 2. Environment Configuration

For a fresh checkout:

```powershell

Copy-Item .env.example .env

notepad .env

```

Replace all required CHANGE\_ME placeholders.

| Variable | Purpose |
|---|---|
| MSSQL\_SA\_PASSWORD | SQL Server administrator password |
| PAYLINK\_JWT\_SECRET | JWT signing secret |
| TOPUPNET\_CALLBACK\_SECRET | Callback authentication secret |
| PAYLINK\_API\_PORT | Host API port, default 8000 |
| ELECTROCO\_SIGNING\_SECRET | ElectroCo request signing secret |
| TOPUPNET\_DUPLICATE\_CALLBACK | Simulate duplicate callbacks |
| PAYLINK\_SMS\_MODE | Simulate SMS success or failure |
| PAYLINK\_RECONCILIATION\_POLL\_INTERVAL | Reconciliation polling interval |
| PAYLINK\_SETTLEMENT\_HOST\_DIRECTORY | Host settlement CSV directory |

Use separate secrets and a strong SQL Server password.

The Docker configuration uses its internal SQL Server hostname and SQL authentication. The local SQL Server settings in `.env.example` are not required for the containerized database connection.

Environment variables already set in the shell can override values in `.env`.

Never commit `.env` or deployment credentials.

## 3. Start the Application

For a fresh development environment:

```powershell

docker compose config --quiet

docker compose up -d --build

docker compose ps -a

```

The `db-init` service applies the database schema and migrations.

It is expected to exit successfully after initialization rather than remain running.

## 4. Docker Services

| Service | Responsibility |
|---|---|
| db | SQL Server 2022 |
| db-init | Schema, migrations and seed data |
| api | FastAPI application |
| electroco | Mock REST v2 biller |
| aquaco | Mock SOAP-style biller |
| topupnet | Mock asynchronous biller |
| notifications-worker | Durable notification delivery |
| resolution-worker | Unknown and stale payment resolution |
| reconciliation-worker | Settlement processing |

Eight services remain running during normal operation. The initialization service is a one-time task.

SQL Server data is persisted in the `mssql\_data` named volume.

The reconciliation worker accesses settlement files through a read-only container mount.

## 5. Health Verification

With the default development port:

```powershell

Invoke-RestMethod http://127.0.0.1:8000/health

Invoke-RestMethod http://127.0.0.1:8000/db-health

```

Expected results:

- API status: healthy.

- Database status: connected.

Inspect service status:

```powershell

docker compose ps -a

```

Inspect logs:

```powershell

docker compose logs --tail 100 api

docker compose logs --tail 100 notifications-worker

docker compose logs --tail 100 resolution-worker

docker compose logs --tail 100 reconciliation-worker

```

Swagger UI:

http://127.0.0.1:8000/docs

## 6. Automated Testing

Run tests against a dedicated disposable test environment, not an existing deployment or a database containing important data.

The GitHub Actions workflow starts the database, mock billers and API without the background workers for its controlled test suites.

Use a fresh PowerShell session and a dedicated Compose project.

Configure test-only credentials in `.env`, ensure port 8010 is free, and run:

```powershell

$env:COMPOSE\_PROJECT\_NAME = "paylink-local-ci"

$env:PAYLINK\_API\_PORT = "8010"

$env:PAYLINK\_SETTLEMENT\_HOST\_DIRECTORY = "./settlements-test"

docker compose config --quiet

docker compose up -d --build --wait --wait-timeout 300 --no-deps db electroco aquaco topupnet

docker compose run --rm --no-deps db-init

docker compose up -d --build --wait --wait-timeout 300 --no-deps api

```

Stop if any command fails.

Verify the test API:

```powershell

Invoke-RestMethod http://127.0.0.1:8010/health

Invoke-RestMethod http://127.0.0.1:8010/db-health

```

Prepare and run the test suite:

```powershell

docker compose cp tests api:/app/tests

docker compose cp .coveragerc api:/app/.coveragerc

docker compose cp requirements-dev.txt api:/app/requirements-dev.txt

docker compose cp scripts/run-ci-tests.sh api:/tmp/run-ci-tests.sh

docker compose exec -T api python -m pip install -r requirements-dev.txt

docker compose exec -T api bash /tmp/run-ci-tests.sh

$LASTEXITCODE

```

An exit code of zero indicates that the test runner completed successfully.

The test runner combines pytest coverage with catalog, wallet, payment, notification repository and reconciliation repository integration coverage.

## 7. Collect Test Evidence

Before removing the test containers:

```powershell

New-Item -ItemType Directory -Force ci-artifacts

docker compose cp api:/app/htmlcov ci-artifacts/htmlcov

docker compose cp api:/app/coverage.xml ci-artifacts/coverage.xml

docker compose cp api:/app/junit.xml ci-artifacts/junit.xml

docker compose logs --no-color > ci-artifacts/docker.log

```

GitHub Actions also uploads these artifacts, together with test output, under `paylink-ci-results`.

## 8. Stop the Test Environment

Verify that the active project is the disposable test project:

```powershell

$env:COMPOSE\_PROJECT\_NAME

```

Stop and remove only that test project's containers:

```powershell

docker compose -p paylink-local-ci down

```

This preserves its named database volume.

Only remove volumes when the test data is no longer needed. Never use volume deletion commands against the deployment project.

## 9. Local Release Deployment

PayLink includes:

- `compose.deploy.yaml`

- `scripts/deploy.ps1`

The deployment script uses the dedicated Compose project `paylink-deployment` and API port 8006.

Before deployment, configure the required database password, JWT secret, callback secret and settlement directory.

When upgrading an existing deployment, preserve its existing database credentials and settlement directory.

From the intended release checkout:

```powershell

powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/deploy.ps1 -Version v1

```

Use a new version identifier for each release.

The deployment script builds versioned application images, starts the infrastructure, initializes the database, starts the API and workers, and verifies the release.

Verify:

```powershell

Invoke-RestMethod http://127.0.0.1:8006/health

Invoke-RestMethod http://127.0.0.1:8006/db-health

```

## 10. Rollback

The deployment script records the previous application image tag.

If the new application release fails within the protected deployment and verification stage, it attempts to restart the previous application images and verify their health.

A simulated failure can be tested after a successful baseline deployment:

```powershell

powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/deploy.ps1 -Version v2 -SimulateFailure

```

A nonzero exit code is expected for the simulated failed release.

The previous release should be restored and pass health verification.

This restores application images only. It does not reverse database migrations or guarantee recovery from every possible infrastructure failure.

The previous images must remain available.

## 11. GitHub Actions Deployment

The deployment job runs only when:

- Backend checks succeed.

- The event is a push to `main`.

- `PAYLINK\_CD\_ENABLED` is set to `true`.

Required runner labels:

- self-hosted

- Windows

- paylink-deploy

Deployment environment:

`local-deployment`

Required GitHub secrets:

- MSSQL\_SA\_PASSWORD

- PAYLINK\_JWT\_SECRET

- TOPUPNET\_CALLBACK\_SECRET

Required repository variable:

- PAYLINK\_SETTLEMENT\_DIRECTORY

Keep automatic deployment disabled until the runner, secrets and settlement directory have been verified.

The workflow is implemented, but successful GitHub-triggered deployment has not yet been independently established.

## 12. Troubleshooting

### Database initialization fails

Check SQL Server health, password configuration and initialization logs.

```powershell

docker compose logs db

docker compose logs db-init

```

### API port is occupied

Choose a free development port using PAYLINK\_API\_PORT.

Do not stop an existing deployment simply to free its port.

### API cannot connect to the database

Check database health and ensure that the configured password matches the existing SQL Server volume.

Changing an environment variable does not automatically change the password stored in an existing database.

### Notifications are not delivered

Check notification worker logs, outbox processing and PAYLINK\_SMS\_MODE.

### Reconciliation reports are missing

Check the configured settlement directory, CSV format, polling interval and reconciliation worker logs.

## 13. Data Protection

- Keep deployment credentials outside version control.

- Preserve database volumes during normal shutdown and upgrades.

- Use separate Compose projects for development, testing and deployment.

- Back up important data before infrastructure or schema changes.

- Do not treat application-image rollback as a database backup.
