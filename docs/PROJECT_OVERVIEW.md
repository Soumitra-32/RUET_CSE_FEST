# Night Watch — Project Overview

**Status:** Documentation package complete. Application implementation has **not** started.
**Primary sources:** `Night_Watch_Problem_Statement.pdf` (17 pages) and `Night_Watch_Rule_Language.pdf` (16 pages).
**Companion source:** `Night_Watch_Night_0.json` — **not present in this workspace** (see §9).

---

## 1. What Night Watch Is

Night Watch is a real-time fraud-rule engine for a fictional bank, Byte City Bank. A grader streams the events of many small simulated banking nights to one HTTP service. For every event the service must:

1. Put the event in the correct position in its night's sequence.
2. Maintain the bank state for that night: balances, reserved holds, freezes, and the complete history of processed events.
3. Read the live ruleset — rules arrive as spoken English and may be replaced mid-night — compile each rule into an exact executable rule, and evaluate it.
4. Return the one correct JSON response synchronously in the HTTP response.

> **OFFICIAL REQUIREMENT** — PS §2 p.5; PS §6 p.7.
> One session is one simulated night. Nothing carries over between sessions. There are no callbacks, no polling endpoints, and nothing for the service to call.

The project is therefore three systems in one deployable service:

- a **stateful transaction ledger** with concurrency-safe balances and holds;
- a **deterministic natural-language rule compiler and evaluator**;
- an **ordered, idempotent event processor** that tolerates late, duplicate, out-of-order, and missing deliveries.

---

## 2. Official Source Hierarchy

| Rank | Source | Authority |
|---|---|---|
| 1 | `Night_Watch_Problem_Statement.pdf` | Authoritative for API, events, bank mechanics, response schema, scoring, timing, reliability, submission. |
| 2 | `Night_Watch_Rule_Language.pdf` | Authoritative for rule language, operators, facts, features, desk wording conventions, 422 behaviour, keyword table. |
| 3 | This `docs/` package | Implementation reference derived from the PDFs; recommendations are labelled. |
| 4 | Code and comments | Must never override the PDFs or this package. |

When the two PDFs appear to differ, the conflict must be recorded in [`KNOWN_RISKS_AND_LIMITATIONS.md`](KNOWN_RISKS_AND_LIMITATIONS.md) and [`DECISION_LOG.md`](DECISION_LOG.md), not silently resolved.

---

## 3. What Is Being Built

### 3.1 Public interface

| Method | Path | Purpose | Source |
|---|---|---|---|
| `GET` | `/health` | Return `{"status":"ok"}` with HTTP 200. | PS §5 p.6 |
| `POST` | `/decide` | Receive one event as JSON and return one response as JSON. | PS §5 p.6 |

The service is deployed by the team at a public HTTPS base URL. No frontend is required or judged. (PS §5 p.6; PS §2 p.5)

### 3.2 Session model

- One session = one simulated night, identified by `session_id`.
- `seq = 1…N`; `seq = 1` is always `SESSION_START`; `seq = N` is `SESSION_END`.
- The grader sends `SESSION_START` alone and waits for the ACK before sending anything else in that night.
- Several nights may run concurrently.
- Events of a night may arrive out of order, more than once, late, or never.
- State is fully isolated per session.

> **OFFICIAL REQUIREMENT** — PS §6 p.7; PS §2 p.5.

### 3.3 The four hard parts

| Twist | Consequence for the implementation |
|---|---|
| Rules are spoken | Compile natural-English rule texts deterministically into conditions, outcomes, and stop flags, using only the keyword table and the desk conventions. Re-read the new ruleset immediately on `RULES_UPDATE`. | 
| Money is real | Enforce available balance, reservations, holds, and concurrency correctness so an account is never overdrawn. |
| Delivery is messy | Order by `seq`, tolerate duplicates, wait a bounded time for gaps, and mark skipped events stale. |
| Mistakes have consequences | A missed fraud may recur later in the same night; Taka saved/lost is scored. |

> **OFFICIAL REQUIREMENT** — PS §3 p.5.

---

## 4. Documentation Map

| Document | Purpose |
|---|---|
| [`OFFICIAL_REQUIREMENTS.md`](OFFICIAL_REQUIREMENTS.md) | Traceable inventory of every important official requirement, with source references, IDs, and status. **Start here.** |
| [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md) | Module boundaries, interactions, runtime topology, transaction decision flow, rule compilation flow, HOLD/verdict lifecycle. |
| [`EVENT_AND_API_SPECIFICATION.md`](EVENT_AND_API_SPECIFICATION.md) | Exact HTTP contracts, event envelopes, all event types and fields, response schema, errors, validation rules. |
| [`RULE_ENGINE_SPECIFICATION.md`](RULE_ENGINE_SPECIFICATION.md) | Rule grammar, operators, facts, all features, compiler design, evaluation semantics, facts projection. |
| [`BUSINESS_LOGIC_AND_STATE.md`](BUSINESS_LOGIC_AND_STATE.md) | Money, balances, pipeline, HOLD capacity, analyst verdicts, FREEZE, INTERNAL transfers, invariants. |
| [`EVENT_PROCESSING_SPECIFICATION.md`](EVENT_PROCESSING_SPECIFICATION.md) | Receive→validate→order→process→persist→respond, gap handling, idempotency, concurrency, crash recovery. |
| [`DATABASE_DESIGN.md`](DATABASE_DESIGN.md) | Entities, relationships, constraints, indexes, ledger, idempotency keys, concurrency control. |
| [`TESTING_AND_VALIDATION_PLAN.md`](TESTING_AND_VALIDATION_PLAN.md) | Test strategy, requirement-to-test matrix, scenarios for every event/decision/reason/feature, undefined cases. |
| [`SECURITY_AND_RELIABILITY.md`](SECURITY_AND_RELIABILITY.md) | Threat model, hardening, availability, monitoring, failure modes, deployment checklist. |
| [`IMPLEMENTATION_ROADMAP.md`](IMPLEMENTATION_ROADMAP.md) | Prioritized build sequence, dependencies, acceptance gates, 4-hour critical path. |
| [`AGENT_WORKING_RULES.md`](AGENT_WORKING_RULES.md) | Mandatory workflow for the implementing AI agent. |
| [`DECISION_LOG.md`](DECISION_LOG.md) | Architectural and technical decisions, alternatives, status. |
| [`KNOWN_RISKS_AND_LIMITATIONS.md`](KNOWN_RISKS_AND_LIMITATIONS.md) | Missing materials, ambiguities, contradictions/tensions, risk register. |
| [`SKILLS.md`](SKILLS.md) | Required engineering skills, why they matter, dependent modules, mistakes to avoid. |

Root-level files:

| File | Purpose |
|---|---|
| [`../AGENTS.md`](../AGENTS.md) | Short, mandatory operating instructions for the coding agent. |
| [`../README.md`](../README.md) | Repository orientation and documentation index. |
| [`../TASK_TRACKER.md`](../TASK_TRACKER.md) | Documentation status, implementation epics, decisions, verification log. |

---

## 5. System at a Glance

```mermaid
flowchart LR
    G[Grader] -->|GET /health| H[HTTP Layer]
    G -->|POST /decide| H
    H --> V[Validation]
    V --> S[Session Manager]
    S --> O[Ordering & Idempotency]
    O --> P[Decision Pipeline]
    P --> L[Ledger & Account State]
    P --> R[Rule Engine]
    R --> C[Rule Compiler]
    R --> F[Feature Engine]
    O --> D[(Durable Store)]
    L --> D
    R --> D
    P --> RES[Response Builder]
    RES --> G
```

The recommended deployment is a **modular monolith**: one HTTP service with clear internal module boundaries and one durable relational database. This is a technical recommendation, not an official technology requirement. The PDFs explicitly allow any language, framework, database, and rule-reading method. (PS §2 p.5)

---

## 6. Non-Goals and Explicit Exclusions

- **No frontend.** Not required and not judged. (PS §2 p.5)
- **No outbound calls required.** There are no callbacks, polling endpoints, or services the solution must call. (PS §2 p.5)
- **No invented fraud checks.** Adding fraud checks not present in the rules makes answers wrong. (RL §1.6 p.7 "Street Tip")
- **No hardcoded Night 0 answers.** Night 0 is a practice reference, not the test set. (PS §14 p.16)
- **No assumption that examples are the whole specification.** The PDFs state rules once and expect generalization. (PS p.4 "Read all of it"; RL §1.7 p.7)
- **No application code in this phase.** The current repository contains only the PDFs and documentation.

---

## 7. Key Official Numbers

| Item | Value | Source |
|---|---|---|
| Build window | 10 Dec 2026, 6:00 PM – 10:00 PM BST | PS §4 p.6 |
| Submissions lock | 10 Dec 2026, 10:00 PM BST | PS §4 p.6 |
| Evaluation window | 10 Dec 10:00 PM – 12 Dec 10:00 PM (48 h) | PS §4 p.6; §12 p.15 |
| Health readiness | up to 90 s before first night | PS §5 p.6; §12 p.15 |
| Per-request timeout | 8 s | PS §5.1 p.6; §12 p.15 |
| Gap timeout | 1500 ms in every night (`config.gap_timeout_ms`) | PS §6.2 p.7 |
| Stagger inside out-of-order wave | at most 100 ms | PS §6.2 p.7 |
| Late copy of dropped event | at least 4 s after its slot was given up | PS §6.2 p.7 |
| Rush-hour size | up to about 30 requests | PS §6.2 p.7; §12 p.15 |
| Scoring total | 100 marks over nine dimensions | PS §11 p.14 |
| Taka penalty multiplier | 1.5× legitimate payments held/declined | PS §11.1 p.15 |

---

## 8. Current Repository State

```
F:\RUET_CSE_FEST
├── Night_Watch_Problem_Statement.pdf
├── Night_Watch_Rule_Language.pdf
├── AGENTS.md
├── README.md
├── TASK_TRACKER.md
└── docs/
    ├── PROJECT_OVERVIEW.md
    ├── OFFICIAL_REQUIREMENTS.md
    ├── SYSTEM_ARCHITECTURE.md
    ├── EVENT_AND_API_SPECIFICATION.md
    ├── RULE_ENGINE_SPECIFICATION.md
    ├── BUSINESS_LOGIC_AND_STATE.md
    ├── EVENT_PROCESSING_SPECIFICATION.md
    ├── DATABASE_DESIGN.md
    ├── TESTING_AND_VALIDATION_PLAN.md
    ├── SECURITY_AND_RELIABILITY.md
    ├── IMPLEMENTATION_ROADMAP.md
    ├── AGENT_WORKING_RULES.md
    ├── DECISION_LOG.md
    ├── KNOWN_RISKS_AND_LIMITATIONS.md
    └── SKILLS.md
```

No application source code, dependency manifest, build file, migration, or running service exists. No dependencies have been installed.

---

## 9. Missing Official Materials

The Problem Statement references a practice-night file:

> **OFFICIAL REQUIREMENT / MISSING MATERIAL** — PS §14 p.16.
> `Night_Watch_Night_0.json` (night `P-03`) is released in the same zip as the statement and Rule Language. It lists every delivery, its wave, and the exact expected status/body.

**Status in this workspace:** absent. The PDFs also reference `Night_Watch_Participant_Guidelines.pdf`; it is also absent.

Consequences:

- The integration-test plan cannot yet use the official Night 0 oracle.
- Several ambiguities (rule combination, reason-code ordering/duplicates, facts scope after a stop, out-of-order response semantics) cannot be resolved against the official example.
- These are recorded as `UNRESOLVED QUESTION` items in [`KNOWN_RISKS_AND_LIMITATIONS.md`](KNOWN_RISKS_AND_LIMITATIONS.md).

The implementing agent must **not** fabricate Night 0 contents. If the file becomes available, use it only as an integration-test reference; never copy its answers into application logic.

---

## 10. Recommended Reading Order for the Implementing Agent

1. This overview.
2. [`OFFICIAL_REQUIREMENTS.md`](OFFICIAL_REQUIREMENTS.md) — complete inventory and traceability.
3. [`EVENT_AND_API_SPECIFICATION.md`](EVENT_AND_API_SPECIFICATION.md) — exact request/response contract.
4. [`RULE_ENGINE_SPECIFICATION.md`](RULE_ENGINE_SPECIFICATION.md) — rule compiler and evaluator.
5. [`BUSINESS_LOGIC_AND_STATE.md`](BUSINESS_LOGIC_AND_STATE.md) — money, holds, verdicts, freezes.
6. [`EVENT_PROCESSING_SPECIFICATION.md`](EVENT_PROCESSING_SPECIFICATION.md) — ordering, gaps, idempotency, concurrency.
7. [`DATABASE_DESIGN.md`](DATABASE_DESIGN.md) and [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).
8. [`TESTING_AND_VALIDATION_PLAN.md`](TESTING_AND_VALIDATION_PLAN.md).
9. [`IMPLEMENTATION_ROADMAP.md`](IMPLEMENTATION_ROADMAP.md), then [`AGENT_WORKING_RULES.md`](AGENT_WORKING_RULES.md).

Do not start coding until steps 1–8 are understood and the unresolved questions in [`KNOWN_RISKS_AND_LIMITATIONS.md`](KNOWN_RISKS_AND_LIMITATIONS.md) have been reviewed.

---

## 11. Glossary

| Term | Meaning | Source |
|---|---|---|
| **Session / night** | One isolated simulated banking night identified by `session_id`. | PS §2 p.5; §6 p.7 |
| **Event** | One JSON delivery with envelope plus type-specific fields. | PS §7 p.7–10 |
| **Envelope** | `session_id`, `seq`, `type`, `ts`, `received_at`. | PS §7.2 p.8 |
| **Money event** | Any event carrying an amount: money-in or money-out. | PS §10.1 p.13 |
| **Money-in event** | `SALARY_CREDIT`, `REMITTANCE_IN`. | PS §10.1 p.13 |
| **Money-out event** | `TRANSFER`, `MFS_CASHOUT`, `CARD_TXN`, `BILL_PAY`. | PS §10.1 p.13 |
| **Available balance** | What is left after approved debits, reserved holds, and credits. | PS §10.1 p.13 |
| **HOLD** | Reserve the amount, lowering available balance until an analyst decides. | PS §10.1 p.13 |
| **FREEZE** | Irreversible account block for the rest of the night. | PS §10.5 p.14 |
| **Ruleset** | `version`, `default`, and a list of rules with `id`, `priority`, `enabled`, `text`. | RL §1.1 p.3; §1.2 p.4 |
| **Rule text** | One piece of natural English expressing condition, outcome, and stop. | RL §1 p.3 |
| **Compiled rule** | `{id, when, then:{decision, reason, freeze}, stop}`. | RL §1.1 p.3 |
| **Fact** | A keyword value: event field, built-in fact, or feature. | RL §1.5 p.5–6 |
| **Feature** | A value computed from the night's history, named `f.<name>`. | RL §1.6 p.6; §2 p.11–15 |
| **Gap timeout** | Bounded wait for a missing seq before giving up its slot. | PS §6.2 p.7 |
| **STALE_SEQ** | Event arrives after the night moved past its seq without it. | PS §8.4 p.12 |
| **422 COMPILATION_FAILED** | Ruleset could not be compiled; takes the seq turn. Never the expected answer. | PS §8.4 p.12; RL §1.8 p.9 |

---

## 12. Status and Compliance Statement

- Both PDFs have been read in full (17 and 16 pages).
- Every important official requirement in this package carries a PDF section/page reference.
- Recommendations are explicitly labelled and separated from official requirements.
- Ambiguities and missing materials are recorded, not silently resolved.
- No application source code has been created or modified.
- No dependencies have been installed.
- Implementation has not started.

See [`../TASK_TRACKER.md`](../TASK_TRACKER.md) for the verification log.
