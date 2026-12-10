# System Architecture

**Status:** Design baseline for implementation.
**Official basis:** PS §2, §5–§12; RL §1–§2.
**Design stance:** A **modular monolith** with a durable relational store. This is a **TECHNICAL RECOMMENDATION**, not an official requirement — the PDFs allow any language, framework, database, and rule-reading method (PS §2 p.5).

---

## 1. Architectural Goals

| Goal | Why | Official anchor |
|---|---|---|
| Correctness over cleverness | Every response field is graded; one wrong decision can change the rest of the night. | PS §11 p.14–15 |
| Deterministic decisions | Same night must always produce same responses. | PS §2 p.5; REQ-NFR-006 |
| Strict session isolation | Nights must not share balances, holds, rules, history, or reputations. | PS §2 p.5; §6 p.7 |
| Bounded waiting | Never wait forever for a lost event; 8 s per request. | PS §6.2 p.7; §12 p.15 |
| Concurrency-safe money | Never approve one withdrawal too many. | PS §3 p.5 |
| Fast rule replacement | `RULES_UPDATE` is live for following events. | PS §9 p.13; RL §1 p.3 |
| Operable for 48 h | No reruns; downtime loses checks. | PS §5.1 p.6; §12 p.15 |

---

## 2. System Context

```mermaid
flowchart TB
    subgraph Grader["Grader (external)"]
        GH[Health probe]
        GD[Event deliveries]
    end

    subgraph Service["Night Watch service (public HTTPS)"]
        API[HTTP API]
        SESS[Session Manager]
        VAL[Validator]
        ORD[Ordering & Idempotency]
        PIPE[Decision Pipeline]
        RULE[Rule Engine]
        FEAT[Feature Engine]
        HOLD[Hold / Verdict / Freeze Manager]
        LEDGER[Ledger & Account State]
        RESP[Response Builder]
    end

    DB[(Durable relational store)]

    GH -->|GET /health| API
    GD -->|POST /decide| API
    API --> VAL
    VAL --> SESS
    SESS --> ORD
    ORD --> PIPE
    PIPE --> RULE
    PIPE --> LEDGER
    RULE --> FEAT
    PIPE --> HOLD
    HOLD --> LEDGER
    PIPE --> RESP
    RESP --> GD

    SESS <--> DB
    ORD <--> DB
    RULE <--> DB
    HOLD <--> DB
    LEDGER <--> DB
```

**Official boundary:** the grader calls only `GET /health` and `POST /decide` (PS §5 p.6). There are no callbacks or polling endpoints (PS §2 p.5).

---

## 3. Module Responsibilities and Boundaries

| Module | Owns | Must not do | Depends on |
|---|---|---|---|
| **HTTP API** (`api`) | Routing, JSON parse/serialize, status codes, request size/time limits, `/health`. | Business decisions, direct ledger mutation, rule evaluation. | Validator, Session Manager, Response Builder. |
| **Validator** (`validation`) | Envelope/type/field validation, error code selection, 400/409/422 classification. | Mutating state; compiling rules. | Event schema, Session Manager (read), Idempotency (read). |
| **Session Manager** (`sessions`) | Session creation, config/accounts, per-session locks, lifecycle, isolation. | Cross-session state; money math. | Store. |
| **Ordering & Idempotency** (`ordering`) | `seq` ordering, gap buffer, stale detection, duplicate detection, payload fingerprints, stored response lookup. | Rule evaluation, ledger mutation. | Store, Session Manager. |
| **Decision Pipeline** (`pipeline`) | Step order 1–7, decision assembly, hold-capacity step, freeze step, apply/store orchestration. | Reimplementing rule semantics or feature definitions. | Ledger, Rule Engine, Hold Manager, Response Builder. |
| **Rule Compiler** (`rules.compiler`) | Deterministic English → condition/outcome/stop AST; ruleset cache; 422 on true compile failure. | Evaluating conditions; touching session state. | Keyword lexicon, operator parser. |
| **Rule Evaluator** (`rules.evaluator`) | Priority/tie ordering, enabled filter, condition truth, stop, default, matched rules, reason codes, freeze flags. | Computing features or ledger effects. | Feature Engine, Facts Resolver. |
| **Feature Engine** (`features`) | All 49 feature definitions over session history; built-in facts. | Caching across sessions without a session key; inventing features. | Event history store, clock/date utilities. |
| **Facts Resolver** (`facts`) | `event.*`, built-in facts, feature values, applicability/missing semantics. | Echoing `event.*` into the response `facts`. | Feature Engine, event payload. |
| **Hold / Verdict / Freeze Manager** (`holds`) | Open holds, release/capture, INTERNAL receiver credit, confirmed-fraud payees, freeze state. | Changing prior responses; undoing a freeze. | Ledger, Store. |
| **Ledger & Account State** (`ledger`) | Opening/available balances, debits, credits, reservations, releases, captures, `balance_after`, invariants. | Deciding whether to approve; reading rules. | Store. |
| **Response Builder** (`response`) | Exact success/error JSON shape, non-money ACK, money-event fields, `facts` projection, explanation. | Adding undocumented fields; changing enum casing. | Pipeline result, Facts Resolver. |
| **Store** (`store`) | Durable persistence, transactions, unique constraints, indexes, migrations. | Business logic. | Database. |

### 3.1 Boundary rules

1. **Validation never mutates.** A 400 must change no state (REQ-VAL-013).
2. **Only the Ledger applies money effects.** The pipeline decides; the ledger applies.
3. **Only the Rule Compiler parses English.** No other module interprets rule text.
4. **Only the Feature Engine computes history aggregates.** No ad-hoc counts in the pipeline.
5. **Only Response Builder shapes JSON.** Other modules return typed results.
6. **Every store query is scoped by `session_id`.** No global account/rule/hold lookups.

---

## 4. Recommended Runtime Topology

```mermaid
flowchart LR
    Internet[Public HTTPS] --> Proxy[TLS / reverse proxy]
    Proxy --> App[Night Watch app<br/>single instance or coordinated instances]
    App --> PG[(PostgreSQL)]
    App --> Logs[Logs / metrics]
    App --> Cache[In-process compiled-rule cache]
```

| Component | Recommendation | Official status |
|---|---|---|
| HTTP server | Any production server with graceful shutdown. | Not specified |
| Database | PostgreSQL (or equivalent ACID store). | Not specified |
| Cache | In-process LRU keyed by ruleset text hash; no cross-session business state. | Not specified |
| Deployment | One instance is simplest and avoids distributed ordering. Multiple instances require shared ordering/locks. | Not specified |
| TLS | Terminate at the platform/proxy; public HTTPS base URL required. | PS §5 p.6 |
| Process model | Async/concurrent HTTP handlers with per-session serialization. | Not specified |

> **TECHNICAL RECOMMENDATION:** Start with **one application instance + one PostgreSQL database**. It removes distributed ordering and duplicate-processing races, fits the ~30-request burst, and is easy to operate for 48 hours. Scale out only with a shared session lock/queue.

---

## 5. Request Lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant G as Grader
    participant A as HTTP API
    participant V as Validator
    participant S as Session Manager
    participant O as Ordering/Idempotency
    participant P as Pipeline
    participant R as Rule Engine
    participant L as Ledger
    participant D as Store

    G->>A: POST /decide {event}
    A->>A: parse JSON, size/time limits
    A->>V: validate envelope + type fields
    V->>S: session lookup
    S->>D: load session/config/accounts
    V-->>A: 400/409/422 OR valid event
    A->>O: submit(session_id, seq, payload)
    O->>D: check stored response / payload hash
    alt duplicate same payload
        O-->>A: stored response
    else duplicate different payload
        O-->>A: 409 PAYLOAD_MISMATCH
    else new event, seq == next
        O->>P: process(event)
    else new event, seq > next
        O->>O: buffer; wait gap_timeout_ms
        O->>P: process in order when gap fills or expires
    else seq < next and no stored response
        O-->>A: 409 STALE_SEQ
    end
    P->>P: steps 1–3 (money-in / frozen / funds)
    P->>R: step 4 (money-out only)
    R->>R: compile/evaluate live ruleset
    P->>P: steps 5–6 (capacity / freeze)
    P->>L: step 7 apply money effect
    L->>D: transaction: update balances, insert ledger/hold/response
    P-->>A: typed result
    A->>A: build JSON response
    A-->>G: HTTP 200 / 4xx
```

### 5.1 Critical path

For a valid new money-out event, the synchronous critical path is:

`parse → validate → session lock → duplicate check → order check → pipeline steps 1–3 → rule compile (cached) → feature queries → rule evaluation → capacity → freeze → ledger transaction → response`.

For a valid non-money event, the path skips the pipeline and returns the exact ACK after validation, ordering, and persistence.

> **TECHNICAL RECOMMENDATION:** Compile rulesets once on `SESSION_START`/`RULES_UPDATE`, not per event. Cache by `(session_id, ruleset_version_seq)` and by text hash. The 8 s limit includes compilation (RL §1.8 p.9), so per-event compilation is avoidable risk.

---

## 6. Transaction Decision Flow

```mermaid
flowchart TD
    START([Valid new money event]) --> IN{Money-in?}
    IN -->|Yes| CREDIT[Credit amount]
    CREDIT --> A1[APPROVE / NONE / no rules]
    A1 --> APPLY1[Set balance_after, store response]

    IN -->|No| FROZEN{Account frozen?}
    FROZEN -->|Yes| A2[DECLINE / ACCOUNT_FROZEN]
    A2 --> APPLY2[No money change, store response]

    FROZEN -->|No| FUNDS{Available >= amount?}
    FUNDS -->|No| A3[DECLINE / INSUFFICIENT_FUNDS]
    A3 --> APPLY3[No money change, store response]

    FUNDS -->|Yes| RULES[Step 4: evaluate live ruleset]
    RULES --> CAP{Decision HOLD and<br/>hour capacity used?}
    CAP -->|Yes| CONV[APPROVE / HOLD_CAPACITY_EXCEEDED<br/>matched_rules unchanged]
    CAP -->|No| FREEZE{Final DECLINE and<br/>matched DECLINE freeze?}
    CONV --> FREEZE
    FREEZE -->|Yes| FRZ[actions = FREEZE<br/>freeze account]
    FREEZE -->|No| NOFRZ[actions = []]
    FRZ --> APPLY4[Step 7: apply money effect<br/>store response]
    NOFRZ --> APPLY4
```

**Official ordering:** PS §10.2 p.13. Steps 5–7 always follow step 4. Steps 2 and 3 short-circuit and are stored with `matched_rules:[]`, `actions:[]`.

### 6.1 Money effect table

| Final decision | Money-out effect | Money-in effect | `balance_after` |
|---|---|---|---|
| `APPROVE` (money-out) | Debit amount; INTERNAL credits receiver | — | Available after debit |
| `APPROVE` (money-in) | — | Credit amount, even if frozen | Available after credit |
| `HOLD` | Reserve amount; INTERNAL receiver not credited yet | — | Available after reservation |
| `DECLINE` | No change | — | Current available |
| `ACK` (non-money) | No change unless verdict side effect | — | Omitted/null |

---

## 7. Rule Compilation and Execution Architecture

```mermaid
flowchart LR
    RS[Ruleset JSON<br/>version/default/rules] --> NORM[Text normalizer]
    NORM --> SEG[Condition/outcome segmentation]
    SEG --> PARSE[Recursive-descent parser<br/>all/any/not + leaves]
    PARSE --> LEX[Keyword lexicon<br/>exact one keyword per phrase]
    PARSE --> OPS[Operator phrase mapper]
    PARSE --> VALUES[Value parser<br/>numbers/quotes/enums/types]
    LEX --> AST[Compiled AST]
    OPS --> AST
    VALUES --> AST
    AST --> VALID{Depth ≤ 5?<br/>Outcome complete?}
    VALID -->|Yes| CACHE[Compiled ruleset cache]
    VALID -->|No| E422[422 COMPILATION_FAILED]
    CACHE --> EVAL[Rule evaluator]
    EVAL --> FEAT[Feature engine]
    EVAL --> FACTS[Facts resolver]
    EVAL --> OUT[Decision, matched rules,<br/>reasons, freeze flag, facts]
```

### 7.1 Compiler boundary

- **Input:** one rule `text` plus the rule's `id`, `priority`, `enabled`.
- **Output:** `{id, when, then:{decision, reason, freeze}, stop}`.
- **Determinism:** same text + same lexicon → same AST. No randomness, no external model, no runtime learning.
- **Undefined keyword:** compiles to a missing fact, not a failure (RL §1 p.4; §1.6 p.6).
- **True compile failure:** only when a valid text cannot be parsed under the published conventions; then 422 (RL §1.8 p.9).

> **TECHNICAL RECOMMENDATION:** Use a hand-written deterministic parser with an explicit lexicon. Do not use an LLM at request time. If an LLM is used offline to derive lexicon patterns, freeze the output into code/data and test it deterministically.

### 7.2 Evaluator boundary

- Sort enabled rules by `(priority asc, id code-point asc)`.
- Evaluate conditions with strict types and missing semantics.
- Track matched ids, reasons, final outcome, freeze flags, and stop.
- If no match, use `default`.
- Return a typed result; do not mutate ledger or response JSON.

**Unresolved:** how multiple matches combine (REQ-RUL-043) and how `reason_codes` is assembled (REQ-RUL-044). See [`DECISION_LOG.md`](DECISION_LOG.md) D-008/D-009.

---

## 8. Ordering and Gap Architecture

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Buffering: seq > next_seq
    Buffering --> Buffering: more events arrive
    Buffering --> Processing: missing seq arrives
    Buffering --> GaveUp: gap_timeout_ms expires
    GaveUp --> Processing: skip missing, drain buffer
    Processing --> Idle: next_seq advanced
    Idle --> Stale: seq < next_seq, no stored response
    Stale --> Idle: 409 STALE_SEQ
    Idle --> Duplicate: stored seq
    Duplicate --> Idle: same payload → stored response
    Duplicate --> Mismatch: different payload
    Mismatch --> Idle: 409 PAYLOAD_MISMATCH
```

### 8.1 Per-session ordering state

| State | Meaning | Recommendation |
|---|---|---|
| `next_seq` | Next seq to process. Starts at 1. | Persist in `sessions`. |
| `pending` | Valid events with `seq > next_seq` waiting for gaps. | In-memory min-heap + durable pending table for crash recovery. |
| `stored_responses` | `seq → response + payload fingerprint`. | `events`/`responses` unique `(session_id, seq)`. |
| `gap_deadline` | Wall-clock deadline for the current earliest gap. | `now + gap_timeout_ms` from first gap observation. |
| `stale_before` | Highest seq given up. | `next_seq - 1` effectively. |

### 8.2 Ordering invariants

1. A session processes exactly one event at a time, in increasing `seq`.
2. No event with `seq > next_seq` is processed before all lower seqs are processed or given up.
3. A seq given up is never processed later; a late copy returns `STALE_SEQ`.
4. A duplicate of a processed seq returns the stored response, even if `seq < next_seq`.
5. A duplicate never enters feature history or applies money twice.
6. No global lock is held across sessions.

> **UNRESOLVED:** the exact HTTP response semantics for a held request and the precise stale boundary. See [`EVENT_PROCESSING_SPECIFICATION.md`](EVENT_PROCESSING_SPECIFICATION.md) §6 and [`KNOWN_RISKS_AND_LIMITATIONS.md`](KNOWN_RISKS_AND_LIMITATIONS.md).

---

## 9. Concurrency Model

### 9.1 Recommended model

```mermaid
flowchart TB
    subgraph SessionA[Session A lock]
        A1[seq 5] --> A2[seq 6] --> A3[seq 7]
    end
    subgraph SessionB[Session B lock]
        B1[seq 3] --> B2[seq 4]
    end
    subgraph SessionC[Session C lock]
        C1[seq 9]
    end
    HTTP1[Request] --> SessionA
    HTTP2[Request] --> SessionB
    HTTP3[Request] --> SessionC
```

- **Per-session serialization** for ordering and money effects.
- **No global lock** across sessions; a slow session must not block others.
- **Concurrent requests for the same session** queue behind the session lock.
- **Concurrent duplicate seq** requests are resolved by the unique `(session_id, seq)` constraint and stored response.
- **Across sessions**, accounts are isolated even if identifiers repeat; no cross-session account contention is expected.

### 9.2 Why per-session serialization is sufficient

Within a session, events are ordered by `seq`, and every money effect is applied in that order. Two events for the same account cannot be processed concurrently because they belong to the same session and are serialized. Across sessions, account state is scoped by `session_id`. This removes the classic lost-update race without a global bottleneck.

> **TECHNICAL RECOMMENDATION:** If multiple application instances are used, replace the in-process session lock with a database advisory lock or a distributed lease keyed by `session_id`. Do not rely on in-process locks in a multi-instance deployment.

### 9.3 Internal transfer lock ordering

Even with per-session serialization, if a future design allows parallel account updates within a session, lock accounts in deterministic `account_id` order (sender/receiver sorted) to avoid deadlocks. For the recommended design, a single session lock makes this unnecessary.

---

## 10. Persistence and Transaction Boundaries

### 10.1 Recommended unit of work per processed event

1. Begin transaction.
2. Re-check idempotency `(session_id, seq)` and payload fingerprint.
3. Apply ledger entries and update account projection.
4. Insert/update hold, confirmed-fraud, capacity usage as needed.
5. Insert processed event + stored response under `(session_id, seq)`.
6. Update `next_seq`.
7. Commit.

If anything fails, roll back; the event is not processed, no money moves, and the service can return an error or retry internally. The response is only returned after commit.

### 10.2 Read/write split

- Feature queries read committed history up to the current event's `seq` (exclusive of the current event).
- The current event is not in history when its features are computed.
- Features that include the current event do so explicitly from the current payload, not by inserting it early.

### 10.3 Crash recovery

- On restart, load sessions, `next_seq`, accounts, holds, rulesets, confirmed fraud, and capacity counters from the store.
- Pending buffered events were not committed; they have no state effect. Their HTTP requests are lost. Do not process them after the client timed out (REQ-API-010 says a timed-out event has no money effect).
- Rebuild any in-memory caches from durable state.

---

## 11. Failure Handling and Recovery

| Failure | Detection | Handling | Official constraint |
|---|---|---|---|
| Malformed JSON | Parse error | 400 `MALFORMED_JSON`; no state. | PS §8.4 p.12 |
| Missing/invalid field | Validator | 400; no state. | PS §8.4 p.12 |
| Unknown session/account | Validator | 400; no state. | PS §8.4 p.12 |
| Duplicate payload mismatch | Fingerprint mismatch | 409; no state. | PS §8.4 p.12 |
| Stale seq | `seq < next_seq` and no stored response | 409; no state. | PS §8.4 p.12 |
| Rule compile failure | Compiler exception/unrecognized text | 422; takes seq turn; failed start/update semantics. | RL §1.8 p.9 |
| Gap timeout | Timer | Skip missing seqs, process buffered, mark stale. | PS §6.2 p.7 |
| DB transient error | Exception/timeout | Retry within request budget; if still failing, return 5xx; no partial commit. | No reruns; availability matters. |
| DB unavailable at startup | Health check | Retry with backoff; `/health` may still return 200 if process is alive? Recommendation: health reflects readiness. | 90 s readiness |
| Process crash | Supervisor | Restart; reload durable state. In-flight requests fail; no rerun. | PS §5.1 p.6 |
| Request exceeds 8 s | Deadline | Abort before commit; return error if possible. Event must have no money effect. | PS §5.1 p.6 |
| External dependency | None required | Do not add one on the synchronous path. | PS §2 p.5 |

> **KNOWN RISK:** A crash after commit but before the HTTP response means the client sees a failure but the state changed. The spec says a timeout has no effect on money (PS §5.1 p.6). To minimize this window, commit immediately before serializing the response and keep response building fast. A fully atomic "commit + response" is impossible over HTTP; document the residual risk.

---

## 12. Security Architecture (Summary)

Detailed in [`SECURITY_AND_RELIABILITY.md`](SECURITY_AND_RELIABILITY.md).

- Public HTTPS only; no undocumented auth requirement.
- Treat all event fields and rule texts as untrusted data.
- Never `eval` rule text; use the deterministic parser.
- Parameterized SQL only.
- Request size, nesting, and time limits.
- Rate limiting that tolerates ~30-request bursts.
- No secrets in logs; synthetic data only.
- `/health` cheap; `/decide` protected by deadlines and concurrency limits.

---

## 13. Observability

| Signal | Why | Suggested metric |
|---|---|---|
| Request latency p50/p95/p99 | 8 s deadline | Histogram by endpoint/type |
| Error rate by status/code | Validation and reliability | Counter |
| Gap timeouts | Out-of-order behavior | Counter per session |
| Duplicates / mismatches / stale | Idempotency/ordering | Counter |
| Rule compile failures | 422 risk | Counter + sample text hash |
| Rule evaluation time | 8 s budget | Histogram |
| Feature query time | Facts dimension | Histogram |
| DB pool/latency/errors | Availability | Gauges/counters |
| Hold capacity conversions | Consequences | Counter |
| Freeze actions / verdicts | Business behavior | Counter |
| Process uptime / restarts | 48 h requirement | Gauge |

> **TECHNICAL RECOMMENDATION:** Log `session_id`, `seq`, `type`, status, and latency for every request. Do not log full memos or sensitive payloads unless needed; they are synthetic but large logs slow the service.

---

## 14. Deployment Architecture

```mermaid
flowchart TB
    subgraph Platform["Hosting platform"]
        TLS[TLS endpoint / HTTPS]
        APP[App process]
        HEALTH[Health probe]
    end
    DB[(Managed PostgreSQL)]
    LOG[Logs/metrics]
    TLS --> APP
    HEALTH --> APP
    APP --> DB
    APP --> LOG
```

### 14.1 Deployment checklist

- [ ] Public HTTPS base URL reachable.
- [ ] `/health` returns 200 within 90 s of cold start.
- [ ] Database migrations run at boot or deploy.
- [ ] Connection pool sized for ~30 concurrent requests.
- [ ] Graceful shutdown with in-flight request draining.
- [ ] Restart policy configured.
- [ ] Backups or durable volume enabled.
- [ ] Logs and metrics retained for the 48-hour window.
- [ ] No external AI/model download at request time.
- [ ] Environment secrets configured outside the repo.

---

## 15. Architecture Decisions and Traceability

| Decision | Status | Official anchor | Document |
|---|---|---|---|
| Modular monolith | TECHNICAL RECOMMENDATION | PS §2 p.5 allows any stack | D-002 |
| Durable relational store | TECHNICAL RECOMMENDATION | PS §12 p.15 uptime; state required | D-004 |
| Deterministic compiler, no runtime LLM | TECHNICAL RECOMMENDATION | PS §2 p.5 allows any method; determinism required | D-003 |
| Per-session serialization | TECHNICAL RECOMMENDATION | PS §3 p.5; §6 p.7 | D-005 |
| Gap buffer + stale marking | TECHNICAL RECOMMENDATION | PS §6.2 p.7; §8.4 p.12 | D-006 |
| Idempotency `(session_id, seq)` + fingerprint | TECHNICAL RECOMMENDATION | PS §6 p.7; §8.4 p.12 | D-007 |
| Last-match-wins rule combination | PROPOSED / UNRESOLVED | RL §1.2 p.4 silent | D-008 |
| One reason per matched rule | PROPOSED / UNRESOLVED | PS §8.2 p.11 ambiguous | D-009 |
| Static union of enabled-rule facts | PROPOSED / UNRESOLVED | PS §8.2 p.11 ambiguous | D-010 |
| Hold capacity keyed by event `ts` hour | OFFICIAL-DERIVED | PS §10.3 p.14 | D-011 |
| Append-only ledger + account projection | TECHNICAL RECOMMENDATION | PS §10.1 p.13 | D-012 |

Full rationale and alternatives are in [`DECISION_LOG.md`](DECISION_LOG.md).

---

## 16. Architecture Acceptance Criteria

1. Every module has one clear responsibility and no circular dependency.
2. All state access is scoped by `session_id`.
3. The pipeline order is exactly PS §10.2.
4. Rule compilation is deterministic and isolated from evaluation.
5. Feature computation reads history in `seq` order and excludes current/duplicates/invalid events as specified.
6. Idempotency and ordering are enforced by durable constraints, not only in-memory checks.
7. A duplicate cannot double-apply money under concurrency.
8. A gap timeout cannot hang a request beyond 8 s.
9. A crash cannot leave a partially applied money effect.
10. The architecture can be implemented as a small service within the hackathon build window.

---

## 17. What This Architecture Does Not Decide

The following are intentionally left to [`DECISION_LOG.md`](DECISION_LOG.md) or [`KNOWN_RISKS_AND_LIMITATIONS.md`](KNOWN_RISKS_AND_LIMITATIONS.md):

- Language/framework/database choice.
- Exact rule-combination semantics.
- Exact `reason_codes` construction.
- Exact facts scope after a stop.
- Exact HTTP response for a buffered request.
- Exact stale boundary.
- Payload equality definition.
- `SESSION_END` finalization.
- Verdict-on-unprocessed-transfer behavior.
- Multi-instance deployment strategy.

These are **UNRESOLVED** or **TECHNICAL RECOMMENDATIONS**, not official requirements.
