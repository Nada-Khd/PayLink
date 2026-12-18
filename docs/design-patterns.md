# PayLink Design Patterns

PayLink implements six principal design patterns.

## 1. Adapter

Owner: Nada AbdelHaliem

Problem:

External billers use different protocols, fields, amount units and

response formats.

Solution:

BillerAdapter provides a common interface for inquiry, payment and

status queries.

Concrete adapters translate ElectroCo REST v2, AquaCo SOAP-style XML

and TopUpNet asynchronous REST responses into common results.

Benefits:

Payment processing does not need biller-specific protocol logic.

Trade-off:

Each adapter must correctly translate errors and uncertain outcomes.

Implementation:

- app/billers/biller\_adapter.py

- app/billers/electroco\_adapter.py

- app/billers/aquaco\_adapter.py

- app/billers/topupnet\_adapter.py

Evidence:

Biller status-query tests and payment integration tests.

## 2. Factory

Owner: Nada AbdelHaliem

Problem:

Payment processing must obtain the appropriate adapter without

hard-coded biller-specific construction logic.

Solution:

The factory discovers adapter classes and constructs the appropriate

adapter using biller configuration.

Benefits:

A new adapter can be discovered without modifying the existing

factory implementation.

Trade-off:

Dynamic discovery requires valid adapter definitions and configuration.

Implementation:

- app/billers/factory.py

Evidence:

- tests/test\_biller\_extensibility.py

The automated extensibility test does not represent a complete

production deployment of a fourth biller.

## 3. Strategy

Owner: Jumana Hany Mohamed

Problem:

Different services require different fee calculation rules.

Solution:

Separate strategies implement fixed, percentage and tiered fees.

Configuration determines the appropriate calculation, with

date-based promotional overrides.

Benefits:

Fee calculations are extensible and configurable.

Trade-off:

Fee configuration must be validated to prevent incorrect charges.

Implementation:

- app/fees.py

Evidence:

- tests/test\_fees.py

## 4. Chain of Responsibility

Owner: Jumana Hany Mohamed

Problem:

Payments must pass multiple fraud checks before funds are reserved.

Solution:

Independent handlers check account blocking, daily limits and

payment velocity. Processing stops at the first rejection.

Benefits:

Fraud checks can be maintained independently.

Trade-off:

Handler order and transactional consistency are important.

Implementation:

- app/fraud/chain.py

- app/fraud/rules.py

Evidence:

- tests/test\_fraud.py

- tests/test\_payment\_fraud\_integration.py

## 5. Observer

Owner: Nada Khaled Badri

Problem:

Payment processing must notify interested components without

depending directly on SMS and push delivery.

Solution:

Payment events are dispatched through observer interfaces.

The evolved architecture uses a durable outbox and notification worker.

Benefits:

Payment processing is decoupled from notification delivery.

Trade-off:

Asynchronous delivery introduces eventual consistency and requires

duplicate protection and recovery mechanisms.

Implementation:

- app/notifications/observer.py

- app/notifications/event\_dispatcher.py

- app/notifications/persistent\_observer.py

- app/events/outbox\_repository.py

Evidence:

- tests/test\_notification\_observer.py

- tests/test\_notification\_event\_dispatcher.py

- tests/integration/smoke\_notification\_worker.py

## 6. Command

Owner: Nada Khaled Badri

Problem:

Notification delivery needs reusable execution and retry logic.

Solution:

Notification commands encapsulate delivery operations.

The retry mechanism records successful or undelivered outcomes.

Benefits:

Delivery execution is separated from message construction and

channel selection.

Trade-off:

Retry limits and failure classification must be managed carefully.

Implementation:

- app/notifications/commands.py

- app/notifications/retry.py

Evidence:

- tests/test\_notification\_commands.py

- tests/test\_notification\_retry.py

- tests/integration/smoke\_sms\_failure.py

## Additional Design Mechanism

Payment lifecycle transitions are controlled by a transition table

and validation guard in app/payments/payment\_state.py.

This mechanism is not counted as a separate State design pattern.

## AI-Assisted Refactoring

The final report contains the detailed pattern examples, reconstructed

AI prompts, response summaries and team critiques.

Reconstructed material must not be treated as an original

timestamped conversation transcript.
