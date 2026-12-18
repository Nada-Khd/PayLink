# PayLink Testing Evidence

## Integrated Local CI Results

The final integrated backend was validated using the CI test runner

against SQL Server and the three mock biller services.

| Measurement | Result |
|---|---|
| Pytest cases passed | 676 |
| Pytest warnings | 3 |
| Combined application coverage | 76.84% |
| Application statements measured | 3268 |
| Statements missed | 757 |
| Combined coverage gate | 70.01% |
| CI test runner exit code | 0 |

The combined coverage includes pytest and integration suite execution.

It is not a separately measured domain-only coverage percentage.

## Integration Suites

The following suites completed successfully during the integrated

local CI run:

- Biller catalog integration.

- Wallet and financial operations.

- Payment processing: 15 of 15 scenarios.

- Notification repository: 19 of 19 scenarios.

- Reconciliation repository: 17 of 17 scenarios.

## Eight Required Hard Cases

| Case | Automated evidence | Result |
|---|---|---|
| Duplicate payment request | smoke\_payment\_processing.py | Passed |
| Biller timeout and unknown payment | smoke\_payment\_processing.py | Passed |
| Failed payment and fund release | smoke\_payment\_processing.py | Passed |
| Concurrent wallet overspending | smoke\_wallet\_payments.py | Passed |
| SMS delivery failure | smoke\_sms\_failure.py | Passed |
| Duplicate asynchronous callback | smoke\_payment\_notifications.py | Passed across separate runs |
| Settlement discrepancy | smoke\_reconciliation\_worker.py and smoke\_settlement\_resolution.py | Passed |
| New biller extensibility | test\_biller\_extensibility.py | Passed |

Integration scripts are located under tests/integration/.

Unit tests are located under tests/.

The extensibility test demonstrates adapter discovery and integration

behavior, not a complete deployment of an additional biller.

## Additional Integrated Validation

### Notification Worker

Successful and failed payments produced persisted SMS and push

notification delivery records.

The SMS failure scenario passed all nine checks, including retry

exhaustion, terminal delivery status, unchanged payment state,

duplicate protection and released task locks.

### Reconciliation

The reconciliation worker smoke suite passed eight scenarios.

These included valid files, duplicates, invalid files, corrected

files and concurrent processing.

The smoke suite invokes worker processing directly and is not

a complete scheduled-container end-to-end test.

### Settlement Resolution

Automated tests covered:

- Confirmed successful settlement.

- Confirmed failed settlement.

- Settlement mismatch.

- Authoritative missing settlement.

- Duplicate processing protection.

- Financial capture and release consistency.

The settlement integration test invokes the resolution service

directly.

### Asynchronous Payments and Notifications

The first integrated notification suite run passed 16 scenarios

and failed one asynchronous scenario.

The remaining scenario required the mock TopUpNet duplicate

callback configuration.

After enabling TOPUPNET\_DUPLICATE\_CALLBACK, the targeted

asynchronous scenario passed, including completed payment,

SMS and push delivery, and duplicate callback evidence.

All 17 scenarios therefore have passing evidence across two runs,

not one uninterrupted successful full-suite run.

The mock configuration was restored after testing.

## Infrastructure Validation

- All 12 database migrations initialized successfully.

- API health endpoint returned healthy.

- Database health endpoint returned connected.

- Three mock billers started successfully.

- Notifications, resolution and reconciliation workers started.

Worker startup alone is not proof of every scheduled recovery

and reconciliation path.

## CI Artifacts

GitHub Actions generates:

- Test output.

- JUnit XML.

- Coverage XML.

- HTML coverage report.

- Docker logs.

The artifact is named paylink-ci-results.

See .github/workflows/ci.yml and scripts/run-ci-tests.sh.

The reported numerical coverage result comes from the verified

local integrated CI execution.

## Outstanding Validation

- Required throughput target was not achieved.

- Separate domain-only coverage was not established.

- Full GitHub-triggered deployment remains unverified.

- Additional live authorization and scheduled-worker checks

&#x20; would strengthen end-to-end evidence.
