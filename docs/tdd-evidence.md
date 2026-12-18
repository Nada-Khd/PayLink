# Test-Driven Development Evidence

This document records genuine commits preserved in the integrated

Git history.

Commit identifiers can be inspected using git show.

## Feature 1: Payment Notification Templates

| Stage | Commit | Description |
|---|---|---|
| RED | 06e3acd | Add failing payment success template test |
| GREEN | 6d3a119 | Implement payment success template |
| RED | 73735d5 | Add failing payment failure template test |
| GREEN | fdba132 | Implement payment failure template |
| REFACTOR | 8d6f3d1 | Extract shared payment message formatter |

The success and failure templates share the final formatting

refactoring.

They are presented as one related feature cycle rather than two

independent complete refactoring cycles.

## Feature 2: Notification Channel Delivery

| Stage | Commit | Description |
|---|---|---|
| RED | 31ad701 | Add failing channel delivery tests |
| GREEN | 380cf1c | Implement channel delivery |
| REFACTOR | d11827d | Centralize channel delivery logic |

The refactoring reduces duplicated channel delivery implementation.

## Feature 3: Reconciliation Development

| Stage | Commit | Description |
|---|---|---|
| RED | ea123c4 | Add failing settlement reader tests |
| GREEN | f6904d1 | Implement settlement reading and validation |
| RED | 13569d1 | Add failing payment comparison tests |
| GREEN | c97e9c0 | Implement payment comparison |
| RED | 758c322 | Add failing report generation tests |
| GREEN | f487158 | Implement report generation and hard case 7 |
| RED | 95c1bce | Add settlement edge-case tests |
| GREEN | 59427f9 | Handle malformed settlement CSV consistently |
| REFACTOR | b549a87 | Expose public reconciliation package interface |

The final refactoring introduces a public package interface and

updates service test imports.

It is a module-level refactoring, not a direct refactoring of

the malformed CSV implementation.

## Additional RED and GREEN Evidence

| Feature | RED | GREEN |
|---|---|---|
| Notification retries | eaf4744 | 0a0848f |
| Payment observer | e2b0694 | 07becbf |
| Notification command | 293d39a | dd78c63 |
| Payment event integration | 7555542 | a867bb4 |

## Verification Commands

&#x20;   git show 06e3acd

&#x20;   git show 6d3a119

&#x20;   git show 8d6f3d1

&#x20;   git show 31ad701

&#x20;   git show 380cf1c

&#x20;   git show d11827d

&#x20;   git show 95c1bce

&#x20;   git show 59427f9

&#x20;   git show b549a87

## Evidence Limitations

The commit history records test-first development and subsequent

implementation and refactoring.

The final integrated test suite passed.

Historical terminal output for every individual RED and GREEN

commit is not reproduced here.

Two directly related feature-level refactoring cycles and a

broader reconciliation module-level refactoring are documented.

The reconciliation evidence should not be misrepresented as a

third independently verified, narrowly scoped refactoring cycle.
