# PayLink — AI prompt log

## Provenance and scope

This log is a retrospective compilation for Phase 1 and Phase 2. Entries 1–5 are a **partial reconstruction** from section 11 of the original Phase 2 report; the original Phase 1 log was not available in the supplied files. Their numbering is provisional and must be reconciled with the original log at the `phase-1` tag. Entry 5 is an explicit missing-record marker, not a recovered prompt. Entries 6–11 preserve the design-pattern cases reported in sections 4 and 11 of the original report; their dates and authors are reported metadata, not independently verified chat timestamps. Entries 12–14 are based on the deployment conversation and observed terminal output. Reconstructed prompts are paraphrases, not verbatim transcripts. Exact model versions are not verified. No TA approval of reconstruction is asserted.

The official student brief, sections 4.1, 4.2 and 5, requires five Phase 1 entries (two improved after incorrect answers), at least five new Phase 2 entries and five rejected or fixed suggestions with reasons, using the table below. Preserve the original Phase 1 records if recovered rather than replacing them with these summaries.

## Phase 1 — requirements and design

| # | Date | Author | Stage | Tool and model | Prompt | Summary of answer | Verdict and why |
|---|---|---|---|---|---|---|---|
| 1 | Phase 1; date unverified | Unverified | Design / state diagram | Unverified | Reconstructed: Model the payment lifecycle, including held funds and uncertain biller outcomes. Return a state diagram. | The report records an AI diagram that moved UNKNOWN directly to FAILED. | Fixed (reported): a timeout does not establish failure. Retain held funds until authoritative resolution. Improved prompt must explicitly forbid automatic refunds from UNKNOWN. |
| 2 | Phase 1; date unverified | Unverified | Design / ER diagram | Unverified | Reconstructed: Produce an ER diagram covering all team modules, their entities and relationships. | The report records missing requirements from other team members. | Fixed (reported): incorporate cross-module requirements before regenerating the ER diagram. |
| 3 | Phase 1; date unverified | Unverified | Design / use cases | Unverified | Reconstructed: Draw the system use cases and make every actor association readable. | The report records a layout that obscured actor connections. | Fixed (reported): reorganize actors and associations for readability. |
| 4 | Phase 1; date unverified | Unverified | Requirements / audit | Unverified | Reconstructed: Define measurable acceptance criteria for financial audit records. | The report records audit criteria without a measurable check. | Fixed (reported): require verifiable audit evidence for money movements. |
| 5 | Phase 1; date unverified | Unverified | Unverified | Unverified | Original prompt unavailable. | The report counts one additional accepted Phase 1 entry but does not identify its content. | Accepted (reported only); rationale and original entry must be recovered. |

## Phase 2 — implementation, refactoring and delivery

| # | Date | Author | Stage | Tool and model | Prompt | Summary of answer | Verdict and why |
|---|---|---|---|---|---|---|---|
| 6 | 2026-11-28 (reported) | Nada A. | Adapter | ChatGPT; model unverified | Reconstructed from report: Act as a Python backend engineer. Refactor three biller protocols behind inquire(), pay() and query_status(). Use Decimal; map ambiguous payment timeouts to UNKNOWN. Return interface, adapter and tests. | Suggested common interface but used float and mapped errors to FAILED. | Fixed: Decimal money, UNKNOWN on ambiguous outcomes and status queries; do not release held funds prematurely. |
| 7 | 2026-11-30 (reported) | Nada A. | Factory | ChatGPT; model unverified | Reconstructed from report: Design a factory that discovers new biller modules from configuration without editing the factory. Reject unknown or disabled billers. Include a discovery test. | Suggested a registry/decorator approach that still required editing existing registration code and omitted active checks. | Rejected: use module discovery and configuration checks. Automated extensibility test is evidence, not a full fourth-biller deployment. |
| 8 | 2026-11-29 (reported) | Jumana | Strategy | Claude; model unverified | Reconstructed from report: Implement DB-driven fixed, percentage and tiered fee strategies. Use Decimal and ROUND_HALF_UP; apply promotions only in their active window. Include boundary tests. | Suggested Decimal constructed from a float, round(), and a separate promotion strategy. | Fixed: exact decimal constants, explicit rounding and date-window override. |
| 9 | 2026-12-02 (reported) | Jumana | Chain of Responsibility | Claude; model unverified | Reconstructed from report: Refactor fraud checks into blocked-account, daily-limit and velocity handlers. Read DB settings, short-circuit failures and prevent concurrent payments bypassing limits. Return code and tests. | Suggested constants, a >5 velocity check, completed-only counting and no locking. | Fixed: correct threshold handling, include relevant pending states, read settings and lock the customer profile. |
| 10 | 2026-12-04 (reported) | Nada K. | Observer | ChatGPT; model unverified | Reconstructed from report: Design payment event observers for SMS and push, isolate observer failures, preserve failure reasons and support a separate worker. Include tests. | Suggested mutable in-process events without exception isolation. | Fixed: immutable event representation and durable outbox with worker processing; payment success must not depend on notification delivery. |
| 11 | 2026-12-06 (reported) | Nada K. | Command | ChatGPT; model unverified | Reconstructed from report: Refactor SMS/push sending into commands with structured delivery results and bounded retries. Avoid blocking the payment request; test retry exhaustion. | Suggested a three-attempt loop, broad exception handling, sleep and boolean results. | Rejected retry implementation: retain command abstraction, use structured results and bounded retry handling. SMS failure smoke test later passed with UNDELIVERED and retry_count=3. |
| 12 | 2026-12-18 | Nada K. | CI/CD / execution | ChatGPT; model unverified | Reconstructed from current conversation: Diagnose the 30-minute deployment timeout. Preserve existing deployment and rollback logic; provide complete files and PowerShell commands. | Suggested direct invocation using a custom non-interactive PowerShell shell and diagnostic logs. The temporary script path was unquoted. | Fixed: the next deployment failed because the Windows path contained spaces. Quote the shell placeholder: `-File "{0}"`. Subsequent main deployment succeeded at 459aabc834e02d262fe8c5f0c2ede05c338e1ae1; four application containers ran that release, API healthy and DB connected. Original timeout cause remains unconfirmed. |
| 13 | 2026-12-18 | Nada K. | CI/CD / validation | ChatGPT; model unverified | Verbatim excerpt: “docker desktop wasnt actually open till this very moment could it be the reason the first 30 min one stopped?” | Distinguished Docker Desktop UI from the running engine; noted docker info had passed and existing containers remained healthy. | Accepted: keep engine and runner available during deployment; do not attribute timeout to closed UI without evidence. |
| 14 | 2026-12-18 | Nada K. | Delivery / verification | ChatGPT; model unverified | Verbatim: “it finally passed now what ?” | Requested remote main commit, running container images, API and DB health, merged-branch and tag checks. | Accepted: terminal output confirmed eight runtime containers, four matching release SHA, healthy API, connected database, no unmerged fetched remote branches and phase-1 tag only. |

## Lessons and counts

| Scope | Entries | Accepted | Fixed | Rejected |
|---|---:|---:|---:|---:|
| Phase 1 (reported; original records incomplete) | 5 | 1 | 4 | 0 |
| Phase 2 design-pattern cases (reported) | 6 | 0 | 4 | 2 |
| Phase 2 deployment interactions (current conversation) | 3 | 2 | 1 | 0 |
| Phase 2 total | 9 | 2 | 5 | 2 |
| Combined reported/compiled total | 14 | 3 | 9 | 2 |

Phase 2 contains seven fixed or rejected suggestions, of which six are report-based reconstructions and one is directly supported by the deployment conversation. AI was useful for interfaces, test ideas, refactoring and diagnostic commands. Its outputs required review for financial correctness, concurrency, durability, retry semantics and Windows shell quoting. Successful CI and deployment do not demonstrate that the 100 payments/second performance target was met; it was not achieved in the earlier benchmark. Local simulated rollback passed, but not every failure scenario was tested.

## Evidence references

- Official PayLink Year Work Project — Student Brief, sections 4 and 5, pp. 11–14.
- Original PayLink Phase 2 Final Report, sections 4 and 11, pp. 3–9 and 12–13 (reported reconstructions).
- Repository: https://github.com/Nada-Khd/PayLink ; deployment correction commit `459aabc834e02d262fe8c5f0c2ede05c338e1ae1` (main merge).
- Relevant implementation areas: `app/billers/`, fee and fraud modules, notifications module, `.github/workflows/ci.yml`, `scripts/deploy.ps1`.
- Deployment conversation on 18 December 2026: failed custom shell invocation, quoted path correction, successful workflow and terminal verification.

Before submission, recover the original Phase 1 log if possible and reconcile its entries, dates and authors. Update the final report's AI statistics to match the final log. Do not count the missing-record marker as a verified original prompt.
