# PayLink Performance Evaluation

## Required Target

Process 100 payments per second for one minute.

## Test Approach

The benchmark sends authenticated HTTP payment requests against

the FastAPI application, SQL Server and mock ElectroCo service.

Independent customers and inquiries are prepared to reduce

duplicate-request interference.

The benchmark implementation is located at:

tests/integration/benchmark\_payments.py

## Initial Target Test

| Measurement | Result |
|---|---|
| Requested rate | 100 requests per second |
| Requested duration | 60 seconds |
| Requests attempted | 6000 |
| Successful HTTP responses | 0 |
| Read timeouts | 1170 |
| HTTP 500 responses | 5 |
| HTTP 400 responses | 4770 |
| Connection errors | 55 |
| Total elapsed time | 1344.293 seconds |

The absence of successful HTTP responses does not establish that

no database transactions committed.

Database connection pool timeout errors were observed.

## Isolated Follow-up Tests

A fresh isolated performance environment was used for subsequent

lower-rate measurements.

| Requested rate | Requests completed | Throughput within test window | P95 latency |
|---|---|---|---|
| 10 requests/sec | 100/100 | 9.9/sec | Approximately 760 ms |
| 20 requests/sec | 200/200 | 11.1/sec | 1203.94 ms |

Completion counts include requests finishing after the intended

load-generation window.

## Optimization Experiments

Experimental database connection pool changes and HTTP client

reuse were evaluated.

Results did not establish a consistent improvement sufficient

to achieve the target.

The experimental changes were reverted.

Database lock and transaction-log wait observations suggested

possible database contention, but did not establish a definitive

performance bottleneck.

## Conclusion

The required 100-payments-per-second target was not achieved.

The tests demonstrate functional payment processing under lower

loads but do not establish production-level throughput.

These measurements were collected on an earlier integrated

development snapshot, not independently repeated on the final

GitHub release.

## Future Improvements

- Profile payment transactions and database locking.

- Measure database and external biller latency separately.

- Review transaction boundaries and indexes.

- Evaluate connection management.

- Repeat controlled benchmarks on dedicated hardware.

- Investigate independent scaling of application workers.

These are proposed improvements, not completed optimizations.
