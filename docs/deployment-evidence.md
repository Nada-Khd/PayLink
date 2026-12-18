# Deployment and Rollback Evidence

## Implementation

Deployment automation is implemented in:

- scripts/deploy.ps1

- compose.deploy.yaml

- .github/workflows/ci.yml

The local deployment uses the dedicated Compose project

paylink-deployment and API port 8006.

Versioned application images are used for the API and three

background workers.

## Successful Local Deployment

Release v8 was deployed successfully.

Observed results:

- Database and three mock billers became healthy.

- All 12 database migrations were ready.

- API and three workers were running with the v8 image.

- API health verification passed.

- Database connectivity verification passed.

- The existing database volume was retained.

- Deployment command returned exit code zero.

## Simulated Failed Release

Release v9 was deployed using the SimulateFailure option.

The deployment script:

1\. Detected v8 as the previous release.

2\. Built and started the v9 application release.

3\. Triggered the simulated failure.

4\. Attempted rollback to v8.

5\. Verified the restored application release.

6\. Reported successful rollback.

The failed deployment returned exit code one, as expected.

## Post-Rollback Verification

Independent checks confirmed:

- API status was healthy.

- Database connectivity was successful.

- API and all three workers were running v8.

- Database and mock billers were healthy.

- Worker startup logs were present.

- Previous and attempted release images remained available.

## Scope of Demonstration

The v8 and v9 releases used the same application source.

The failure was deliberately simulated to validate the deployment

rollback mechanism.

This was not a demonstration involving a genuinely defective

application implementation.

Rollback restores previous application images.

It does not reverse database migrations or cover every possible

build, initialization or infrastructure failure.

The database volume was verified before the rollback exercise.

A separate post-rollback volume identity inspection was not

recorded.

## GitHub Actions

The CI workflow performs linting, compilation, Docker validation,

database initialization, automated testing, coverage enforcement

and artifact collection.

A conditional deployment job is implemented for successful pushes

to main when PAYLINK\_CD\_ENABLED is true.

The job requires a configured self-hosted Windows runner,

deployment secrets and a settlement directory.

Hosted CI checks passed during integration.

Local deployment and simulated-failure rollback were demonstrated.

### Successful GitHub Actions Deployment

An end-to-end GitHub Actions workflow run on `main` completed successfully.

Verified run details:

- Workflow: PayLink CI/CD
- Trigger: Push to `main`
- Commit: `459aabc834e02d262fe8c5f0c2ede05c338e1ae1`
- GitHub Actions run ID: `50330669700`
- Overall workflow status: Success
- Duration: 3 minutes and 7 seconds
- CI artifact: `paylink-ci-results`

GitHub Actions run:

https://github.com/Nada-Khd/PayLink/actions/runs/50330669700

Two Node.js 20 deprecation warnings were reported for GitHub Actions dependencies. They did not cause the workflow to fail.
