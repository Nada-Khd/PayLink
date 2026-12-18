#!/usr/bin/env bash

set -euo pipefail

cd /app

export PYTHONPATH=/app:/app/tests/integration
export PAYLINK_NOTIFICATIONS_ENABLED=false

rm -rf /tmp/paylink-ci-coverage
mkdir -p /tmp/paylink-ci-coverage

export COVERAGE_FILE=/tmp/paylink-ci-coverage/.coverage

python -m coverage erase

run_suite() {
    local name="$1"
    shift

    echo ""
    echo "===== Running $name ====="

    COVERAGE_FILE="/tmp/paylink-ci-coverage/.coverage.$name" \
        python -m coverage run "$@"
}

run_suite unit -m pytest tests -q --junitxml=/app/junit.xml

run_suite catalog tests/integration/smoke_biller_catalog.py

run_suite wallet tests/integration/smoke_wallet_payments.py

run_suite payments tests/integration/smoke_payment_processing.py

run_suite notifications tests/integration/smoke_notification_repository.py

run_suite reconciliation tests/integration/smoke_reconciliation_repository.py

echo ""
echo "===== Combining coverage ====="

python -m coverage combine --keep /tmp/paylink-ci-coverage

echo ""
echo "===== Generating coverage reports ====="

python -m coverage html -d /app/htmlcov
python -m coverage xml -o /app/coverage.xml

echo ""
echo "===== Checking coverage threshold ====="

mapfile -t source_files < <(
    find app -name "*.py" ! -path "app/testing/*" | sort
)

python -m coverage report \
    --fail-under=70.01 \
    "${source_files[@]}"

echo ""
echo "===== ALL CI CHECKS PASSED ====="
