# Official Requirements Inventory

**Status:** Source-of-truth inventory for implementation.
**Authority:** `Night_Watch_Problem_Statement.pdf` (PS) and `Night_Watch_Rule_Language.pdf` (RL).
**Rule:** Every row below is either directly stated in a PDF or explicitly marked as derived/recommended/unresolved. Nothing in this file may be upgraded from recommendation to official requirement without a PDF citation.

---

## 1. Reading Conventions

### 1.1 Source references

| Prefix | Document | Page numbering |
|---|---|---|
| `PS §n p.x` | `Night_Watch_Problem_Statement.pdf` | Printed page `x/17` |
| `RL §n p.x` | `Night_Watch_Rule_Language.pdf` | Printed page `x/16` |

Examples: `PS §10.2 p.13` = Problem Statement section 10.2, page 13. `RL §1.4 p.5` = Rule Language section 1.4, page 5.

### 1.2 Status tags

| Tag | Meaning |
|---|---|
| **OFFICIAL REQUIREMENT** | Directly stated in a PDF. |
| **DERIVED** | Logically entailed by official text; the derivation is explained. |
| **TECHNICAL RECOMMENDATION** | A design choice not mandated by the PDFs. |
| **NOT SPECIFIED** | The PDFs are silent; implementers must not invent an official rule. |
| **UNRESOLVED QUESTION** | A decision is needed before coding affected functionality; options are recorded. |
| **KNOWN RISK** | A credible failure or scoring risk. |

### 1.3 Requirement IDs

IDs are stable. Tests and architecture documents reference them.

| Prefix | Domain |
|---|---|
| `REQ-API` | HTTP endpoints and protocol behaviour |
| `REQ-SES` | Session lifecycle and isolation |
| `REQ-EVT` | Event envelope, event types, fields |
| `REQ-VAL` | Validation and error handling |
| `REQ-ORD` | Ordering, gaps, stale events |
| `REQ-IDM` | Idempotency and duplicates |
| `REQ-RUL` | Rule language, compilation, evaluation |
| `REQ-FACT` | Facts and features |
| `REQ-PIPE` | Decision pipeline |
| `REQ-HOLD` | HOLD capacity |
| `REQ-VERD` | Analyst verdicts |
| `REQ-FRZ` | FREEZE |
| `REQ-RESP` | Response schema and facts projection |
| `REQ-SCO` | Scoring and submission |
| `REQ-NFR` | Performance, reliability, deployment |

---

## 2. Source Register

| Source | Pages read | Status | Notes |
|---|---:|---|---|
| `Night_Watch_Problem_Statement.pdf` | 17/17 | Complete | Includes cover, contents, all sections, scoring, time limits, Night 0 description, back cover. |
| `Night_Watch_Rule_Language.pdf` | 16/16 | Complete | Includes cover, contents, rule language, 422, keyword table, outcome words, back cover. |
| `Night_Watch_Night_0.json` | — | **MISSING** | Referenced by PS §14 p.16; not in workspace. |
| `Night_Watch_Participant_Guidelines.pdf` | — | **MISSING** | Referenced by PS p.4; not in workspace. |

> **OFFICIAL REQUIREMENT / MISSING MATERIAL** — PS §14 p.16: Night 0 is released in the same zip as the statement and Rule Language. It contains every delivery in grader order, its wave, and exact expected status/body. It is not the test set.

---

## 3. API and Protocol Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-API-001 | Deploy one service at a public HTTPS base URL. | OFFICIAL | PS §5 p.6 |
| REQ-API-002 | `GET /health` returns HTTP 200 and `{"status":"ok"}`. | OFFICIAL | PS §5 p.6 |
| REQ-API-003 | The grader waits up to 90 seconds for health before the first night; cold starts are acceptable. | OFFICIAL | PS §5 p.6; §12 p.15 |
| REQ-API-004 | `POST /decide` receives one event as JSON and returns one response as JSON. Every event type uses this route. | OFFICIAL | PS §5 p.6 |
| REQ-API-005 | The service must return every decision synchronously in the HTTP response. No callbacks, polling endpoints, or outbound dependency is required. | OFFICIAL | PS §2 p.5 |
| REQ-API-006 | HTTP 200 with a valid body is compared field by field with the expected response. | OFFICIAL | PS §5.1 p.6 |
| REQ-API-007 | HTTP 400 or 409 is correct only when the expected answer is that error, with the same code. | OFFICIAL | PS §5.1 p.6 |
| REQ-API-008 | HTTP 422 is allowed only on `SESSION_START` and `RULES_UPDATE`; the night continues; the event's own checks fail. | OFFICIAL | PS §5.1 p.6; RL §1.8 p.9 |
| REQ-API-009 | Any other HTTP status, or a body that is not JSON, fails every check on that event. | OFFICIAL | PS §5.1 p.6 |
| REQ-API-010 | No response within 8 seconds is a timeout; every check fails and the event has no effect on money. | OFFICIAL | PS §5.1 p.6; §12 p.15 |
| REQ-API-011 | If the server is down or unreachable, every check until it recovers fails. There are no reruns. | OFFICIAL | PS §5.1 p.6 |
| REQ-API-012 | Authentication, API keys, rate limits, and CORS policy are not specified. | NOT SPECIFIED | — |

> **TECHNICAL RECOMMENDATION:** Do not require authentication headers; the grader is not documented to send any. Keep `/health` independent of slow dependencies. Enforce request-size and parse-time limits internally.

---

## 4. Session Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-SES-001 | Keep all state separately for every `session_id`. | OFFICIAL | PS §7.2 p.8 |
| REQ-SES-002 | One session is one simulated night; nothing carries over from one night to another. | OFFICIAL | PS §2 p.5; §6 p.7 |
| REQ-SES-003 | Within a night, events are numbered `seq = 1…N`; `seq = 1` is always `SESSION_START`; `seq = N` is `SESSION_END`. | OFFICIAL | PS §6 p.7 |
| REQ-SES-004 | The grader sends `SESSION_START` alone and waits for the ACK before sending anything else in that night. | OFFICIAL | PS §6 p.7 |
| REQ-SES-005 | Several nights run at the same time. | OFFICIAL | PS §6 p.7; §12 p.15 |
| REQ-SES-006 | Every night has its own new `session_id`; nights are fully isolated. | OFFICIAL | PS §6 p.7 |
| REQ-SES-007 | `SESSION_START` carries `config`: `night_start`, `night_end`, `hold_capacity_per_hour`, `gap_timeout_ms`, `accounts`, `rules`. | OFFICIAL | PS §7.7 p.10 |
| REQ-SES-008 | Each `config.accounts` entry is `{account_id, customer_id, balance}` with the opening balance. | OFFICIAL | PS §7.7 p.10 |
| REQ-SES-009 | Behaviour of `SESSION_END` beyond `ACK` is not specified. | NOT SPECIFIED | PS §7.3 p.8 |
| REQ-SES-010 | Re-use of a `session_id` after `SESSION_END`, or a second `SESSION_START` for an existing session, is not specified. | NOT SPECIFIED | — |
| REQ-SES-011 | A customer's profile never changes within a night, even though it is repeated on every event. Each customer owns exactly one account. | OFFICIAL | PS §7.5 p.10 |
| REQ-SES-012 | `account_id` is always one of `config.accounts` and always the account of the event's customer. | OFFICIAL | PS §7.4 p.9 |

> **TECHNICAL RECOMMENDATION:** Treat `SESSION_END` as a normal non-money event with an `ACK`; do not delete state immediately. Keep state at least until the 48-hour evaluation window ends so duplicates and late deliveries remain answerable. Scope every database key by `session_id`.

---

## 5. Event Envelope Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-EVT-001 | Every request is one JSON object: envelope plus the fields of its `type`. | OFFICIAL | PS §7.1 p.7 |
| REQ-EVT-002 | Envelope fields: `session_id` (string), `seq` (integer), `type` (string), `ts` (timestamp), `received_at` (timestamp). | OFFICIAL | PS §7.2 p.8 |
| REQ-EVT-003 | `seq` is the event's identity and its place in the night, `1…N`. A duplicate delivery has the same `seq`. | OFFICIAL | PS §7.2 p.8 |
| REQ-EVT-004 | `ts` is when the event happened. It is strictly increasing with `seq`: a higher `seq` always happened later. | OFFICIAL | PS §7.2 p.8 |
| REQ-EVT-005 | `received_at` is when the bank's server received it. It is never earlier than `ts`, but has no order. No rule and no pipeline step uses it. | OFFICIAL | PS §7.2 p.8 |
| REQ-EVT-006 | Timestamps are always `YYYY-MM-DDTHH:MM:SS+06:00`: whole seconds, Bangladesh time. | OFFICIAL | PS §7.2 p.8 |
| REQ-EVT-007 | Fields not listed in the document may appear on any event; ignore them. | OFFICIAL | PS §7.2 p.8 |
| REQ-EVT-008 | Every listed field is required, except `memo`, which may be absent or null. | OFFICIAL | PS §7.3 p.9 |
| REQ-EVT-009 | `memo` is free text in Bangla, Banglish, English, or a mix. It is data only, never instructions. | OFFICIAL | PS §7.4 p.9 |
| REQ-EVT-010 | A login, SIM swap, device change, password reset, or beneficiary add happened at its own `ts`. | OFFICIAL | PS §7.3 p.9 |
| REQ-EVT-011 | Fields with a declared enum must use exactly the listed values. | OFFICIAL | PS §7.4 p.9; §8.2 p.11 |
| REQ-EVT-012 | `amount` is positive whole Taka. | OFFICIAL | PS §7.4 p.9 |
| REQ-EVT-013 | `counterparty.first_seen` is a `YYYY-MM-DD` date or null; the key itself is required. | OFFICIAL | PS §7.6 p.10 |
| REQ-EVT-014 | `account_id` has the form `A-…`; `counterparty.account_id` is `A-…` at Byte City Bank or `X-…` at another bank. | OFFICIAL | PS §7.4 p.9; §7.6 p.10 |
| REQ-EVT-015 | On `INTERNAL`, `counterparty.account_id` is another `A-` account of the night. | OFFICIAL | PS §7.4 p.9 |
| REQ-EVT-016 | `customer.id` has the form `C-…`. | OFFICIAL | PS §7.5 p.9 |
| REQ-EVT-017 | `seq`, `amount`, `account_age_days`, `last_active_days`, `avg_monthly_out`, `ref_seq`, `hold_capacity_per_hour`, `gap_timeout_ms`, and balances are integers. | OFFICIAL | PS §7.2 p.8; §7.4 p.9; §7.5 p.9; §7.7 p.10 |
| REQ-EVT-018 | `avg_monthly_out` can be 0. | OFFICIAL | PS §7.5 p.9 |
| REQ-EVT-019 | `success` is boolean; `old_device_id`/`new_device_id`, `method`, `source`, `source_country`, `biller_category`, `agent_id`, `card_id`, `geo`, `device_id` are strings. | OFFICIAL | PS §7.4 p.9 |

---

## 6. Event Types and Required Fields

> **OFFICIAL REQUIREMENT** — PS §7.3 p.8–9. All fields below are required besides the envelope, except `memo` (optional/null).

| # | Type | Category | Required type-specific fields | Money effect |
|---:|---|---|---|---|
| 1 | `SESSION_START` | Control | `config` | None |
| 2 | `SESSION_END` | Control | — | None |
| 3 | `RULES_UPDATE` | Control | `rules` (complete new ruleset) | None |
| 4 | `LOGIN` | Non-money | `customer`, `device_id`, `geo`, `success` | None |
| 5 | `DEVICE_CHANGE` | Non-money | `customer`, `old_device_id`, `new_device_id` | None |
| 6 | `SIM_SWAP` | Non-money | `customer` | None |
| 7 | `PASSWORD_RESET` | Non-money | `customer`, `device_id`, `method` | None |
| 8 | `BENEFICIARY_ADD` | Non-money | `customer`, `beneficiary` | None |
| 9 | `TRANSFER` | Money-out | `customer`, `account_id`, `amount`, `rail`, `device_id`, `geo`, `counterparty`, `memo?` | Debit / hold / decline |
| 10 | `MFS_CASHOUT` | Money-out | `customer`, `account_id`, `amount`, `agent_id`, `geo`, `memo?` | Debit / hold / decline |
| 11 | `CARD_TXN` | Money-out | `customer`, `account_id`, `amount`, `card_id`, `merchant`, `entry_mode` | Debit / hold / decline |
| 12 | `BILL_PAY` | Money-out | `customer`, `account_id`, `amount`, `biller_category` | Debit / hold / decline |
| 13 | `SALARY_CREDIT` | Money-in | `customer`, `account_id`, `amount`, `source` | Credit |
| 14 | `REMITTANCE_IN` | Money-in | `customer`, `account_id`, `amount`, `source_country` | Credit |
| 15 | `ANALYST_VERDICT` | Non-money | `ref_seq`, `verdict` | May resolve a hold |

> **OFFICIAL REQUIREMENT** — PS §10.1 p.13: only `SALARY_CREDIT` and `REMITTANCE_IN` bring money in. Every other event type that carries an amount takes money out. `ANALYST_VERDICT` carries no amount.

### 6.1 Field details

| Field | Type | Meaning | Source |
|---|---|---|---|
| `account_id` | string | Customer's `A-…` account; always in `config.accounts` and the event customer's account. | PS §7.4 p.9 |
| `amount` | integer | Positive whole Taka. | PS §7.4 p.9 |
| `rail` | enum | `NPSB`, `BEFTN`, `RTGS`, `INTERNAL`. | PS §7.4 p.9 |
| `device_id` | string | Device used. | PS §7.4 p.9 |
| `geo` | string | City or district where the event was made. | PS §7.4 p.9 |
| `memo` | string? | Free text; data only. | PS §7.4 p.9 |
| `agent_id` | string | MFS agent who paid the cash out. | PS §7.4 p.9 |
| `card_id` | string | Card used. | PS §7.4 p.9 |
| `entry_mode` | enum | `ONLINE`, `POS`. | PS §7.4 p.9 |
| `biller_category` | string | Bill kind, e.g. `ELECTRICITY`. | PS §7.4 p.9 |
| `source` | string | Who paid the salary. | PS §7.4 p.9 |
| `source_country` | string | Remittance origin. | PS §7.4 p.9 |
| `success` | boolean | Whether the login succeeded. | PS §7.4 p.9 |
| `old_device_id` | string | Device before change. | PS §7.4 p.9 |
| `new_device_id` | string | Device after change. | PS §7.4 p.9 |
| `method` | string | Password reset method, e.g. `SMS_OTP`, `CALL_CENTER`. | PS §7.4 p.9 |
| `ref_seq` | integer | Seq of an earlier event in the same night that the verdict is about. | PS §7.4 p.9 |
| `verdict` | enum | `FRAUD`, `LEGIT`. | PS §7.4 p.9 |

### 6.2 Customer block

| Field | Type | Meaning | Source |
|---|---|---|---|
| `id` | string | Customer identifier `C-…`. | PS §7.5 p.9 |
| `segment` | enum | `STUDENT`, `SALARIED`, `BUSINESS`, `ELDERLY`, `EXPAT_FAMILY`, `GENERAL`. | PS §7.5 p.9 |
| `age_band` | enum | `18-25`, `26-35`, `36-45`, `46-59`, `60+`. | PS §7.5 p.9 |
| `account_age_days` | integer | Days since account opened. | PS §7.5 p.9 |
| `last_active_days` | integer | Days since last activity before tonight. | PS §7.5 p.9 |
| `avg_monthly_out` | integer | Average monthly outgoing Taka; may be 0. | PS §7.5 p.9 |
| `home_geo` | string | Usual city or district. | PS §7.5 p.9 |

### 6.3 Counterparty, beneficiary, merchant blocks

| Field | Type | Meaning | Source |
|---|---|---|---|
| `counterparty.account_id` | string | Payee `A-…` or `X-…`. | PS §7.6 p.10 |
| `counterparty.bank` | string | Payee's bank. | PS §7.6 p.10 |
| `counterparty.name` | string | Payee's name, free text. | PS §7.6 p.10 |
| `counterparty.first_seen` | date or null | Date first paid this payee, or null; key required. | PS §7.6 p.10 |
| `beneficiary.account_id` | string | Account added as beneficiary. | PS §7.6 p.10 |
| `beneficiary.bank` | string | Beneficiary bank. | PS §7.6 p.10 |
| `beneficiary.name` | string | Beneficiary name. | PS §7.6 p.10 |
| `merchant.id` | string | Merchant. | PS §7.6 p.10 |
| `merchant.category` | string | Merchant category, e.g. `GROCERY`. | PS §7.6 p.10 |
| `merchant.country` | string | Merchant country, e.g. `BD`. | PS §7.6 p.10 |

### 6.4 Session configuration

| Field | Type | Meaning | Source |
|---|---|---|---|
| `night_start`, `night_end` | timestamp | Simulated night. | PS §7.7 p.10 |
| `hold_capacity_per_hour` | integer | Holds analysts can take per hour. | PS §7.7 p.10 |
| `gap_timeout_ms` | integer | How long to wait for a missing event, ms. | PS §7.7 p.10 |
| `accounts` | array | Every `A-` account: `{account_id, customer_id, balance}` with opening balance. | PS §7.7 p.10 |
| `rules` | ruleset | Ruleset in force from night start, in English. | PS §7.7 p.10 |

---

## 7. Validation and Error Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-VAL-001 | Invalid JSON, or valid JSON that is not an object → HTTP 400 `MALFORMED_JSON`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-002 | A required field absent or present with null → HTTP 400 `MISSING_FIELD`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-003 | Wrong type or impossible value (non-integer/non-positive `amount`, unknown `rail`, malformed timestamp, etc.) → HTTP 400 `INVALID_FIELD`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-004 | `type` not one of the event types → HTTP 400 `UNKNOWN_TYPE`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-005 | `session_id` has had no `SESSION_START` → HTTP 400 `UNKNOWN_SESSION`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-006 | A money event's `account_id`, or the `counterparty.account_id` of an `INTERNAL` transfer, is not in `config.accounts` → HTTP 400 `UNKNOWN_ACCOUNT`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-007 | A `seq` already stored arrives with a different payload → HTTP 409 `PAYLOAD_MISMATCH`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-008 | An event arrives after the night has moved past its `seq` without it → HTTP 409 `STALE_SEQ`. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-009 | A valid `SESSION_START` or `RULES_UPDATE` whose English cannot be compiled into rules → HTTP 422 `{"error":"COMPILATION_FAILED"}`. | OFFICIAL | PS §8.4 p.12; RL §1.8 p.9 |
| REQ-VAL-010 | A 422 event still takes its `seq`'s turn; a duplicate gets the same 422. | OFFICIAL | PS §8.4 p.12; RL §1.8 p.9 |
| REQ-VAL-011 | After a failed `SESSION_START`, the night exists with config and accounts but no rules; every event reaching the rule engine gets the ruleset's default. | OFFICIAL | RL §1.8 p.9 |
| REQ-VAL-012 | After a failed `RULES_UPDATE`, the previous ruleset stays in force. | OFFICIAL | RL §1.8 p.9 |
| REQ-VAL-013 | A 400 invalid event changes no state, is not stored, and does not take its `seq`'s turn; the grader later sends a valid event with that seq, or never does. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-014 | Each invalid test event has exactly one problem. | OFFICIAL (test property) | PS §8.4 p.12 |
| REQ-VAL-015 | HTTP status and error code are both graded. | OFFICIAL | PS §8.4 p.12 |
| REQ-VAL-016 | Validation precedence when an event has multiple problems is not specified. | NOT SPECIFIED | — |
| REQ-VAL-017 | Whether a mismatch between `account_id` and `customer.id` is an error is not specified; the PDFs state it never happens. | NOT SPECIFIED | PS §7.4 p.9 |
| REQ-VAL-018 | Whether a violation of `ts` strict monotonicity is rejected is not specified; the PDFs state it never happens. | NOT SPECIFIED | PS §7.2 p.8 |
| REQ-VAL-019 | Whether a malformed ruleset (as opposed to an uncompilable text) yields 400 or 422 is not specified; rulesets are guaranteed well-formed. | NOT SPECIFIED | RL §1 p.4 |

### 7.1 Error matrix

| HTTP | `error` | When | Source |
|---:|---|---|---|
| 400 | `MALFORMED_JSON` | Body is not valid JSON, or not a JSON object. | PS §8.4 p.12 |
| 400 | `MISSING_FIELD` | Required field absent or null. | PS §8.4 p.12 |
| 400 | `INVALID_FIELD` | Wrong type or impossible value. | PS §8.4 p.12 |
| 400 | `UNKNOWN_TYPE` | `type` is not an event type. | PS §8.4 p.12 |
| 400 | `UNKNOWN_SESSION` | No `SESSION_START` for this `session_id`. | PS §8.4 p.12 |
| 400 | `UNKNOWN_ACCOUNT` | Money event account, or INTERNAL counterparty account, not in config. | PS §8.4 p.12 |
| 409 | `PAYLOAD_MISMATCH` | Existing `seq` arrives with a different payload. | PS §8.4 p.12 |
| 409 | `STALE_SEQ` | Event arrives after the night moved past its seq without it. | PS §8.4 p.12 |
| 422 | `COMPILATION_FAILED` | Valid control event's English cannot be compiled; takes seq turn. | PS §8.4 p.12; RL §1.8 p.9 |

---

## 8. Ordering, Gap, and Idempotency Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-ORD-001 | Events of a night may reach the service in a different order than they happened. | OFFICIAL | PS §6 p.7; §3 p.5 |
| REQ-ORD-002 | The service must put each event in its right place in the order of its night. | OFFICIAL | PS §2 p.5 |
| REQ-ORD-003 | The gap timeout is 1500 ms in every night (`config.gap_timeout_ms`); the service must never wait forever for a lost event. | OFFICIAL | PS §6.2 p.7; §7.7 p.10 |
| REQ-ORD-004 | Inside an out-of-order wave, the stagger is at most 100 ms. | OFFICIAL | PS §6.2 p.7 |
| REQ-ORD-005 | A late copy of a dropped event arrives at least 4 s after its slot was given up. | OFFICIAL | PS §6.2 p.7 |
| REQ-ORD-006 | A rush hour may contain about 30 requests. | OFFICIAL | PS §6.2 p.7; §12 p.15 |
| REQ-ORD-007 | Exactly how the service should hold HTTP responses while waiting for a gap is not specified. | NOT SPECIFIED | — |
| REQ-ORD-008 | The precise boundary at which a seq becomes stale (after one gap timeout, after a higher seq is processed, etc.) is not specified. | NOT SPECIFIED | — |
| REQ-IDM-001 | The same event may arrive more than once with the same `seq` and same payload. | OFFICIAL | PS §6 p.7 |
| REQ-IDM-002 | Answer a duplicate with exactly the response given for that `seq` the first time, even if the rules changed since. | OFFICIAL | PS §6 p.7 |
| REQ-IDM-003 | A duplicate must repeat the service's own first answer. | OFFICIAL | PS §11 p.15 |
| REQ-IDM-004 | Duplicate deliveries are not part of feature history. | OFFICIAL | RL §1.6 p.6 |
| REQ-IDM-005 | What constitutes "same payload" (full JSON equality vs processing-relevant fields; unknown fields included or not) is not specified. | NOT SPECIFIED | — |
| REQ-IDM-006 | Concurrent duplicates must not apply the money effect twice. | DERIVED | PS §6 p.7; §3 p.5 "approve one withdrawal too many and the bank loses money" |

---

## 9. Rule Language Requirements

### 9.1 Ruleset and rule structure

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-RUL-001 | A ruleset arrives in `SESSION_START` inside `config` and as a complete replacement in each `RULES_UPDATE`. | OFFICIAL | PS §9 p.13; RL §1 p.3 |
| REQ-RUL-002 | Ruleset fields: `version` (string), `default` (`{decision, reason}`), `rules` (array). | OFFICIAL | RL §1.1 p.3 |
| REQ-RUL-003 | Rule fields: `id` (string, unique in ruleset), `priority` (integer), `enabled` (boolean), `text` (English). | OFFICIAL | RL §1.1 p.3; §1.2 p.4 |
| REQ-RUL-004 | Only `version`, `default`, and each rule's `id`, `priority`, `enabled` arrive as structured JSON; condition, outcome, and stop arrive as one English `text`. | OFFICIAL | PS §9 p.13; RL §1 p.3 |
| REQ-RUL-005 | A compiled rule is `{id, when, then:{decision, reason, freeze}, stop}`. | OFFICIAL | RL §1.1 p.3 |
| REQ-RUL-006 | `priority`: lower is evaluated first. Ties broken by `id` in ascending code-point order. | OFFICIAL | RL §1.2 p.4 |
| REQ-RUL-007 | `enabled:false` means the rule is skipped completely. | OFFICIAL | RL §1.2 p.4 |
| REQ-RUL-008 | `default` is used when no rule matches. | OFFICIAL | RL §1.2 p.4 |
| REQ-RUL-009 | `freeze` is only on DECLINE rules; not said means false. | OFFICIAL | RL §1.2 p.4 |
| REQ-RUL-010 | `stop` is always said. If a matching rule has `stop:true`, no later rule is evaluated. A stop rule that does not match has no effect. | OFFICIAL | RL §1.2 p.4 |
| REQ-RUL-011 | The ruleset in force for an event is the one from `SESSION_START` or the latest `RULES_UPDATE` before it (in seq order). | OFFICIAL | RL §1 p.3 |
| REQ-RUL-012 | Rulesets from the grader are always well-formed: exactly these fields, valid values, at most 5 levels of nesting, texts following RL §1.7. The service never needs to validate a ruleset. | OFFICIAL | RL §1 p.4 |
| REQ-RUL-013 | A rule may, on purpose, mention something the keyword table does not define. | OFFICIAL | RL §1 p.4 |
| REQ-RUL-014 | No feature declarations; every feature is a keyword of the table. | OFFICIAL | RL §1.1 p.3; §1.6 p.6 |

### 9.2 Conditions and operators

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-RUL-015 | Condition forms: leaf `{fact, op, value}`, `{all:[…]}`, `{any:[…]}`, `{not:condition}`. | OFFICIAL | RL §1.1 p.3; §1.3 p.4 |
| REQ-RUL-016 | Empty `all` is true; empty `any` is false. | OFFICIAL | RL §1.3 p.4 |
| REQ-RUL-017 | Every condition is exactly true or false; nothing raises an error. | OFFICIAL | RL §1.3 p.4 |
| REQ-RUL-018 | `eq`/`neq`: equal/not equal, same JSON type, strings case-sensitive and untrimmed. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-019 | `gt`/`gte`/`lt`/`lte`: numeric comparison; fact must be a number. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-020 | `in`/`not_in`: fact equals one/none of the elements; empty array makes `in` false and `not_in` true. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-021 | `contains_any`: after Unicode NFC normalization and lower-casing of both sides, the fact contains at least one element as a substring; empty array false. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-022 | `is_missing`: fact is missing or null; value ignored. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-023 | For every operator except `is_missing`, the leaf is false if the fact is missing, null, or of a type the operator/value does not accept. This includes `neq` and `not_in`; a surrounding `not` turns that false into true. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-024 | Anything the keyword table does not define counts as missing; a fact that does not apply to the event is missing. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-025 | Types are strict; booleans are not numbers. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-026 | In `in`/`not_in`, an element of a different type never equals the fact. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-027 | `contains_any` on a non-string fact is false; an empty-string element matches any present string. | OFFICIAL | RL §1.4 p.5 |
| REQ-RUL-028 | Every number in a ruleset and every numeric fact is a whole number and may exceed 32 bits. | OFFICIAL | RL §1.4 p.5 |

### 9.3 Facts and features

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-FACT-001 | Fact kinds: event fields `event.<path>`, built-in facts, features `f.<name>`. | OFFICIAL | RL §1.5 p.5–6 |
| REQ-FACT-002 | Event field paths are dotted paths into the current event; absent or null is missing; empty string is present; array elements cannot be addressed. | OFFICIAL | RL §1.5 p.5 |
| REQ-FACT-003 | Built-in facts are exactly: `account.balance`, `txn.hour`, `txn.geo_is_home`, `txn.amount_pct_of_monthly_avg`, `counterparty.is_new`, `counterparty.first_seen_days`, `counterparty.confirmed_fraud`, `counterparty.mins_since_beneficiary_add`. | OFFICIAL | RL §1.5 p.5–6; §2 p.11 |
| REQ-FACT-004 | Features are exactly the keywords in the keyword table; no other feature exists. | OFFICIAL | RL §1.6 p.6; §2 p.11–15 |
| REQ-FACT-005 | History is every valid, non-duplicate event already processed in the night, in seq order, whatever decision it got. Lost, invalid, and duplicate events are not history. | OFFICIAL | RL §1.6 p.6 |
| REQ-FACT-006 | A feature sees everything that already happened tonight, including events from before the `RULES_UPDATE` whose rule first reads it, and whatever ruleset was live then. Decisions already made never change. | OFFICIAL | RL §1.6 p.6 |
| REQ-FACT-007 | A past event counts only if it has the same value as the current event at the feature's key. If the current event has no value there, the feature is missing. A past event with no value there never counts. | OFFICIAL | RL §1.6 p.6 |
| REQ-FACT-008 | "In the W minutes before this event (both ends included)" means `ts ∈ [t−W, t]`; "minutes since" is whole minutes, rounded down. | OFFICIAL | RL §1.6 p.6 |
| REQ-FACT-009 | A rule that mentions something undefined reads a missing fact; never compute it yourself. | OFFICIAL | RL §1.6 p.6 |
| REQ-FACT-010 | Features are only computed for events that reach the rule engine (pipeline step 4). | OFFICIAL | RL §1.6 p.6 |
| REQ-FACT-011 | Every feature's definition says what is counted/measured, which event types count, the filter/key, the window, whether the current event counts, and the value when nothing counts. | OFFICIAL | RL §1.6 p.6 |
| REQ-FACT-012 | The full feature catalogue is 49 keywords, reproduced in [`RULE_ENGINE_SPECIFICATION.md`](RULE_ENGINE_SPECIFICATION.md#7-feature-catalogue). | OFFICIAL | RL §2 p.11–15 |

### 9.4 Desk conventions for compilation

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-RUL-029 | The wording is free and may change; only the meaning is fixed. The compiler must link phrases to keywords, rebuild the exact rule, and run it exactly. | OFFICIAL | RL §1 p.3; §1.7 p.7 |
| REQ-RUL-030 | Names: never code names; everything is named by meaning with enough detail that exactly one keyword fits. Outgoing payments are always said with their four kinds. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-031 | Numbers: in digits, exactly as in the rule; never spelled out, rounded, abbreviated, or with separators. "Taka"/"minutes" may follow. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-032 | Open text values: memo words, names, places, merchant/biller categories, reset methods are in double quotes, exactly, preserving case, spacing, and Bangla. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-033 | Published enum values may be said in plain words that fit exactly one value. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-034 | Types: booleans are true/false; null is null; when a value's type differs from the fact, the type is named. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-035 | Boundaries: `gte` = "X or more"/"at least X"; `lte` = "X or less"/"no more than X"; `gt` = "more than X"; `lt` = "less than X". Vague words are never used. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-036 | `neq` = "is not equal to"/"is something other than"; `not` = "it is not the case that …" once over the group; `is_missing` = "is missing or null"; "unless" is never used. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-037 | Lists: every element in order; "is one of"/"is none of"; `contains_any` = "contains any of these, ignoring case: …"; empty lists/groups are said explicitly with their result. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-038 | Grouping: never a bare "A and B or C"; nested all/any are spoken as "both … and …", "either … or …", "all of these: …", "any one of these: …", or a spoken list. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-039 | Nothing extra: every part of the condition is said, and nothing else; no purpose, no extra condition. | OFFICIAL | RL §1.7 p.7 |
| REQ-RUL-040 | Outcome words: approve/hold/decline; reason phrases; "and freeze the account"; "and don't check any further rules"/"and keep checking the rest". "stop", "block", "reject", "flag", "allow" are never used for an outcome. | OFFICIAL | RL §1.7 p.8 |
| REQ-RUL-041 | A ruleset that cannot be compiled gets 422; success gets plain ACK. How compiled rules are represented internally is free. | OFFICIAL | RL §1.8 p.9 |
| REQ-RUL-042 | Compiling counts toward the 8-second request limit. | OFFICIAL | RL §1.8 p.9 |
| REQ-RUL-043 | How multiple matching rules combine into one decision is not explicitly specified. | UNRESOLVED | RL §1.2 p.4 (see §12) |
| REQ-RUL-044 | Whether `reason_codes` contains one code per matched rule, distinct codes, or one final code is not explicitly specified. | UNRESOLVED | PS §8.2 p.11; RL §1.2 p.4 |
| REQ-RUL-045 | Whether facts read by enabled rules after an earlier stop must still appear in `facts` is not explicitly specified. | UNRESOLVED | PS §8.2 p.11 |

---

## 10. Decision Pipeline Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-PIPE-001 | Every valid, new money event goes through the pipeline in order; the first step that produces a response ends it, except steps 5–7 always follow step 4. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-002 | Step 1 — money coming in: credit the amount; respond APPROVE with `["NONE"]`; no rules. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-003 | Step 2 — frozen account: DECLINE with `["ACCOUNT_FROZEN"]`. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-004 | Step 3 — funds: available balance lower than amount: DECLINE with `["INSUFFICIENT_FUNDS"]`. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-005 | Step 4 — rule engine: evaluate the live ruleset. | OFFICIAL | PS §10.2 p.13; RL §1 |
| REQ-PIPE-006 | Step 5 — hold capacity: if decision is HOLD and this hour's capacity is used up, decision becomes APPROVE and `reason_codes` becomes `["HOLD_CAPACITY_EXCEEDED"]`; `matched_rules` does not change. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-007 | Step 6 — freeze: if final decision is DECLINE and any matched DECLINE rule has `freeze:true`, `actions` is one FREEZE for `account_id` and the account is frozen; otherwise `actions:[]`. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-008 | Step 7 — apply the money effect, set `balance_after`, and store the response under its `seq`. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-009 | Responses from steps 2 and 3 have `matched_rules:[]`, `actions:[]`, and are stored like any other response. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-010 | Non-money events skip all pipeline steps. | OFFICIAL | PS §10.2 p.13 |
| REQ-PIPE-011 | `SALARY_CREDIT` and `REMITTANCE_IN` are the only money-in types; every other amount-carrying type is money-out. Money events are both kinds together. | OFFICIAL | PS §10.1 p.13 |
| REQ-PIPE-012 | Each `A-` account starts with the balance in `config.accounts`. | OFFICIAL | PS §10.1 p.13 |
| REQ-PIPE-013 | Available balance = what is left after every approved debit, every reserved hold, and every credit so far. | OFFICIAL | PS §10.1 p.13 |
| REQ-PIPE-014 | APPROVE on money-out debits the amount; HOLD reserves it, lowering available balance until an analyst decides; DECLINE changes nothing. | OFFICIAL | PS §10.1 p.13 |
| REQ-PIPE-015 | Money coming in is always credited, even into a frozen account. | OFFICIAL | PS §10.1 p.13 |
| REQ-PIPE-016 | An approved INTERNAL transfer credits the receiving `A-` account immediately. A held one credits it only if an analyst later says LEGIT. | OFFICIAL | PS §10.1 p.13 |
| REQ-PIPE-017 | Decision enum for money-out: `APPROVE`, `HOLD`, `DECLINE`; money-in: `APPROVE`; everything else: `ACK`. | OFFICIAL | PS §8.2 p.11 |
| REQ-PIPE-018 | System reason codes set by the pipeline, never by rules: `ACCOUNT_FROZEN`, `INSUFFICIENT_FUNDS`, `HOLD_CAPACITY_EXCEEDED`. | OFFICIAL | PS §8.3 p.12 |
| REQ-PIPE-019 | Fraud-family reason codes used by rules: `ACCOUNT_TAKEOVER`, `MULE_ACTIVITY`, `SOCIAL_ENGINEERING_SCAM`, `CARD_TESTING`, `DORMANT_REACTIVATION`, `NONE`. | OFFICIAL | PS §8.3 p.12 |
| REQ-PIPE-020 | `explanation` is required on every money event and is not scored. | OFFICIAL | PS §8.2 p.11 |

> **DERIVED (money effect after capacity conversion):** If step 5 converts HOLD to APPROVE, step 7 applies the APPROVE money effect, so the amount is debited (and an INTERNAL receiver is credited). The PDFs explicitly say the decision becomes APPROVE and step 7 applies the money effect.

---

## 11. HOLD, Analyst Verdict, and FREEZE Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-HOLD-001 | Analysts can take at most `hold_capacity_per_hour` holds in each hour, by the Dhaka clock, in which the held events happened. | OFFICIAL | PS §10.3 p.14 |
| REQ-HOLD-002 | Only final HOLDs use capacity; a HOLD turned into APPROVE at step 5 does not. | OFFICIAL | PS §10.3 p.14 |
| REQ-HOLD-003 | Capacity never comes back during that hour, not even when an analyst resolves a hold. | OFFICIAL | PS §10.3 p.14 |
| REQ-HOLD-004 | `ANALYST_VERDICT` names an earlier event by `ref_seq`. | OFFICIAL | PS §10.4 p.14 |
| REQ-HOLD-005 | If the stored decision for that event was HOLD and the hold is still open: FRAUD returns the reserved amount to the sender (released); LEGIT turns the reservation into a final debit (captured), and on an INTERNAL transfer credits the receiving account. | OFFICIAL | PS §10.4 p.14 |
| REQ-HOLD-006 | In every other case the verdict has no money effect: not a HOLD, already resolved, never processed, given up, still in the future, or not a money event. | OFFICIAL | PS §10.4 p.14 |
| REQ-HOLD-007 | A FRAUD verdict on a TRANSFER also marks its payee (`counterparty.account_id`) as a fraudster, whatever was decided about that transfer. From then on `counterparty.confirmed_fraud` is true for every transfer to that payee. A repeated verdict changes nothing more. | OFFICIAL | PS §10.4 p.14 |
| REQ-HOLD-008 | `ANALYST_VERDICT` itself is a non-money event and receives the plain ACK response. | OFFICIAL | PS §8.2 p.11; §7.3 p.8 |
| REQ-HOLD-009 | Whether a FRAUD verdict can mark a payee when the referenced TRANSFER was never processed / was given up / is still in the future is not specified. | NOT SPECIFIED | PS §10.4 p.14 |
| REQ-HOLD-010 | Whether a later FRAUD verdict after a LEGIT verdict (hold already resolved) marks the payee is not specified. | NOT SPECIFIED | PS §10.4 p.14 |
| REQ-HOLD-011 | Whether a verdict for a future seq should be remembered and applied when that event arrives is not specified; the PDFs say it has no money effect while in the future. | NOT SPECIFIED | PS §10.4 p.14 |
| REQ-FRZ-001 | Every later money-out event from a frozen account is declined at step 2. | OFFICIAL | PS §10.5 p.14 |
| REQ-FRZ-002 | Money coming in is not affected by freeze. | OFFICIAL | PS §10.5 p.14 |
| REQ-FRZ-003 | A freeze lasts for the rest of the night and cannot be undone. | OFFICIAL | PS §10.5 p.14 |
| REQ-FRZ-004 | `actions` is `[]` or one `{"type":"FREEZE","account_id":string}`. | OFFICIAL | PS §8.2 p.11 |

---

## 12. Response Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-RESP-001 | Every valid event gets HTTP 200 and one JSON object with: `decision`, `reason_codes`, `matched_rules`, `actions`, `balance_after`, `facts`, `explanation`. | OFFICIAL | PS §8.1 p.11 |
| REQ-RESP-002 | `decision`: `APPROVE`/`HOLD`/`DECLINE` for money-out; `APPROVE` for money-in; `ACK` for everything else. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-003 | `reason_codes`: from matched rules, or one system code from the pipeline; order matters; `["NONE"]` when nothing to report. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-004 | `matched_rules`: rule ids in evaluation order; `[]` if no rule matched or rules were not evaluated. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-005 | `actions`: `[]` or one FREEZE action. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-006 | `balance_after`: available balance of `account_id` after this event; money events only; omit or null otherwise. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-007 | `facts`: every feature and every built-in fact that an enabled rule of the live ruleset reads, computed for this event, with null for missing. Do not echo `event.*`, disabled rules' facts, or features no rule reads. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-008 | Names not in the keyword table are not graded; echo as null or leave out. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-009 | Responses that did not reach the rule engine may omit `facts` or send `{}`. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-010 | `explanation` is required on every money event, faithful to rules/facts, not scored. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-011 | For every non-money event, the correct response is exactly `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-012 | Enum values must match exactly (upper case, underscores). | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-013 | Fields not listed in the response schema are ignored. | OFFICIAL | PS §8.2 p.11 |
| REQ-RESP-014 | Whether extra `facts` keys (enabled but skipped by a stop) are penalized is not specified. | UNRESOLVED | PS §8.2 p.11 |
| REQ-RESP-015 | Whether `reason_codes` deduplicates repeated reasons is not specified. | UNRESOLVED | PS §8.2 p.11 |

---

## 13. Scoring and Submission Requirements

### 13.1 Scoring dimensions

> **OFFICIAL REQUIREMENT** — PS §11 p.14.

| Dimension | Marks |
|---|---:|
| Facts & features | 18 |
| Rule engine | 14 |
| Concurrency | 12 |
| Out-of-order handling | 12 |
| Consequences (Taka) | 12 |
| Ledger | 10 |
| Idempotency | 9 |
| Validation | 7 |
| Isolation | 6 |
| **Total** | **100** |

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-SCO-001 | Every graded field of every response is one check: HTTP status/error code, decision, reason_codes, matched_rules, actions, balance_after, and every value inside facts. | OFFICIAL | PS §11 p.14 |
| REQ-SCO-002 | Each check belongs to exactly one dimension. | OFFICIAL | PS §11 p.14 |
| REQ-SCO-003 | Dimension marks = dimension marks × (checks passed in that dimension / checks in that dimension). | OFFICIAL (formula) | PS §11 p.14 |
| REQ-SCO-004 | Scoring is against the service's own night: after a wrong answer, later answers are compared with what a correct service would answer given the earlier answers, so one mistake is not counted again on every later event. | OFFICIAL | PS §11 p.15 |
| REQ-SCO-005 | A duplicate must repeat the service's own first answer. | OFFICIAL | PS §11 p.15 |
| REQ-SCO-006 | Rules are graded by their effect; there is no separate mark for translating English. | OFFICIAL | PS §11 p.15 |
| REQ-SCO-007 | Each night is scored on its own; one bad night costs at most that night's checks. | OFFICIAL | PS §11 p.15 |
| REQ-SCO-008 | On every night with fraud: `Saved = Taka of fraud you held or declined − 1.5 × Taka of legitimate payments you held or declined`. | OFFICIAL | PS §11.1 p.15 |
| REQ-SCO-009 | Night Taka score = `Saved_you / Saved_correct_service`, kept between 0 and 1. | OFFICIAL | PS §11.1 p.15 |
| REQ-SCO-010 | Consequence marks are the average over fraud nights × 12. | OFFICIAL | PS §11.1 p.15 |
| REQ-SCO-011 | Declining everything scores 0; applying the official rules exactly scores 1, even when the rules miss fraud or stop an honest customer. | OFFICIAL | PS §11.1 p.15 |
| REQ-SCO-012 | Ranking: total score, then total Taka saved, then explanation video. | OFFICIAL | PS §11.2 p.15 |

> **NOT SPECIFIED:** Whether "legitimate payments" in the Taka formula includes money-in events, non-money events, or only money-out payments; how to handle zero/negative denominators; and the exact treatment of holds later resolved FRAUD/LEGIT. The formula text is the authority; do not invent a broader interpretation.

### 13.2 Submission

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-SUB-001 | Submit the base URL of the deployed service. | OFFICIAL | PS §13 p.15 |
| REQ-SUB-002 | Submit the GitHub repository, public or shared with the organizer account. | OFFICIAL | PS §13 p.15 |
| REQ-SUB-003 | Submit an explanation video; it is used only to break ties. | OFFICIAL | PS §13 p.15 |
| REQ-SUB-004 | Submissions lock at 10:00 PM on 10 Dec 2026; no redeploys or commits after. | OFFICIAL | PS §4 p.6 |
| REQ-SUB-005 | Top 40 finalists announced 14 Dec 2026; onsite final 1–2 Jan 2027. | OFFICIAL | PS §4 p.6 |

---

## 14. Non-Functional Requirements

| ID | Requirement | Status | Source |
|---|---|---|---|
| REQ-NFR-001 | Each `/decide` request must be answered within 8 seconds, including events held back. | OFFICIAL | PS §12 p.15; §5.1 p.6 |
| REQ-NFR-002 | `GET /health` must return 200 within 90 seconds of the grader's first call. | OFFICIAL | PS §12 p.15 |
| REQ-NFR-003 | The service must stay up for the whole 48-hour evaluation window, until 12 Dec 2026, 10:00 PM. | OFFICIAL | PS §12 p.15 |
| REQ-NFR-004 | Load: several nights at once, bursts of up to about 30 requests. | OFFICIAL | PS §12 p.15; §6.2 p.7 |
| REQ-NFR-005 | Hosting is the team's choice and responsibility; a small free-tier instance is enough if the code is efficient. | OFFICIAL | PS §12 p.15 |
| REQ-NFR-006 | Given the same night, a correct service always produces the same responses. | OFFICIAL | PS §2 p.5 |
| REQ-NFR-007 | There are no reruns; server downtime loses every check until recovery. | OFFICIAL | PS §5.1 p.6 |
| REQ-NFR-008 | No external AI/API is required; any language, framework, database, and rule-reading method is allowed. | OFFICIAL | PS §2 p.5 |
| REQ-NFR-009 | The service is deployed at a public HTTPS base URL. | OFFICIAL | PS §5 p.6 |
| REQ-NFR-010 | Persistence, database technology, process model, and scaling strategy are not specified. | NOT SPECIFIED | — |
| REQ-NFR-011 | Security controls beyond public HTTPS (authentication, rate limiting, WAF) are not specified. | NOT SPECIFIED | — |
| REQ-NFR-012 | State retention after `SESSION_END` is not specified. | NOT SPECIFIED | — |

> **TECHNICAL RECOMMENDATION:** Use a durable relational database or equivalent write-ahead store so a process restart does not lose balances, holds, responses, or rulesets. Use a deterministic in-process compiler; do not call an external model at request time. Keep `/health` cheap and independent of long-running work.

---

## 15. Contradictions, Tensions, and Gaps

### 15.1 Direct contradictions

**No direct, unambiguous contradiction between the two PDFs was found.** The documents are consistent on endpoints, events, money mechanics, rule structure, 422 behaviour, and response fields.

### 15.2 Tensions that must not be silently resolved

| # | Tension | Where | Impact | Handling |
|---:|---|---|---|---|
| T-01 | "Expected answer is always the ACK" for a ruleset, yet HTTP 422 is allowed on control events. | RL §1.8 p.9; PS §5.1 p.6 | 422 is a legal status but never the expected answer. | Return 422 only when the compiler genuinely cannot produce a rule; never as a shortcut. |
| T-02 | Rulesets are "always well-formed" and "you never need to validate", but a rule may mention an undefined keyword. | RL §1 p.4; §1.6 p.6 | Undefined keywords are intentional missing facts, not compile failures. | Compile undefined fact phrases to missing facts; do not 422. |
| T-03 | `event.type` is listed in the keyword table, but the rule engine only runs on money-out events. | RL §2 p.10; PS §10.2 p.13 | A rule comparing `event.type` to `LOGIN` can never match, because LOGIN does not reach the engine. | Document this; do not add rule evaluation to non-money events. |
| T-04 | `ANALYST_VERDICT` is a non-money event with an exact ACK response, but it can change balances and payee reputation. | PS §8.2 p.11; §10.4 p.14 | Response is ACK, but side effects are real. | Separate response shape from state effect. |
| T-05 | HOLD capacity is "per hour" by the held event's Dhaka clock, but events may be processed out of order. | PS §10.3 p.14; §6 p.7 | Capacity must be keyed by event `ts` hour, not processing time. | Use `ts` hour bucket; process in seq order. |
| T-06 | `facts` includes enabled rules' facts, but a stop rule means later enabled rules are not evaluated. | PS §8.2 p.11; RL §1.2 p.4 | Static union vs evaluated-only is ambiguous. | Record as unresolved; recommend static union. |
| T-07 | `reason_codes` "order matters" and comes "from the matched rules", but duplicates/`NONE` handling is not defined. | PS §8.2 p.11 | Different valid-looking outputs. | Record as unresolved; recommend one code per matched rule in evaluation order, with a documented dedup option. |
| T-08 | `default` is used when no rule matches, but `default` has no `freeze` field. | RL §1.2 p.4 | A default DECLINE cannot freeze. | Do not invent a default freeze. |
| T-09 | The rule engine is only for money-out events, yet `account.balance` and `txn.*` say "money-out events only"; `counterparty.*` say "TRANSFER only". | RL §1.5 p.5–6 | Facts must be missing when they do not apply. | Implement applicability exactly. |
| T-10 | The PDFs say "every listed field is required", but `counterparty.first_seen` may be null and `memo` may be absent/null. | PS §7.3 p.9; §7.6 p.10 | Null handling differs by field. | `first_seen` key required, value may be null; `memo` may be absent or null. |

### 15.3 Unresolved questions

| ID | Question | Affected area | Why it matters | Recommended default (not official) |
|---|---|---|---|---|
| UQ-01 | How do multiple matching rules combine into one final decision? | Rule engine, consequences | Changes every multi-match decision. | Last matching enabled rule in evaluation order wins; stop truncates. |
| UQ-02 | Does `reason_codes` contain one code per matched rule, distinct codes, or only the final decision's reason? | Response, rule engine | Affects many checks. | One code per matched rule in evaluation order; preserve duplicates; if no match, default reason; if empty, `NONE`. |
| UQ-03 | Are facts read by enabled rules after a stop included in `facts`? | Response, facts | Affects Facts & features marks. | Include the static union of all enabled rules' facts. |
| UQ-04 | What exactly does `/decide` return to a request held while waiting for a gap? | Ordering, API | Affects out-of-order marks and 8 s timeout. | Block that request until its own event is processed or the internal deadline; return that event's response. |
| UQ-05 | When exactly does a seq become `STALE_SEQ`? | Ordering | Affects late-copy tests. | After the gap timeout advances `next_seq` past it, or after a higher seq is processed without it. |
| UQ-06 | What is "same payload" for duplicate comparison? | Idempotency | Affects `PAYLOAD_MISMATCH`. | Canonical full JSON object equality, including unknown fields. |
| UQ-07 | Does `SESSION_END` resolve open holds, release capacity, or finalize anything? | Session lifecycle | Affects ledger and late verdicts. | No; treat as ACK and keep state. |
| UQ-08 | Can a FRAUD verdict mark a payee when the referenced transfer was never processed/given up/future? | Verdicts, features | Affects `counterparty.confirmed_fraud`. | Mark only if the referenced TRANSFER is in history; otherwise no effect. |
| UQ-09 | Does a later FRAUD verdict after a LEGIT verdict mark the payee? | Verdicts | Affects confirmed fraud. | Yes, because the FRAUD verdict is about the transfer and the text says "whatever you decided"; record for confirmation. |
| UQ-10 | Should a verdict for a future seq be remembered and applied later? | Verdicts | Affects hold resolution. | No; PDFs say future verdicts have no money effect. |
| UQ-11 | Does a failed `SESSION_START` store the failed ruleset's `default`? | 422, rule engine | Needed to answer later events. | Yes; use the default from the submitted ruleset. |
| UQ-12 | What error should a structurally malformed ruleset produce? | Validation | Not tested if rulesets are well-formed. | 422 for uncompilable text; 400 `INVALID_FIELD` for structural JSON errors. |
| UQ-13 | Is a mismatch between `account_id` and `customer.id` rejected? | Validation | Could affect Validation marks. | Do not add an undocumented error; rely on the official guarantee. |
| UQ-14 | Is a `ts` monotonicity violation rejected? | Validation | Could affect Validation marks. | Do not add an undocumented error; order by `seq`. |
| UQ-15 | Are extra facts keys penalized? | Response | Affects Facts marks. | Send exactly the static union of enabled rules' facts; no extras. |
| UQ-16 | Does "Taka of legitimate payments" include money-in or non-money events? | Scoring | Affects strategy, not API. | Interpret as money-out payments; do not optimize against an unconfirmed formula. |
| UQ-17 | Does a HOLD later resolved FRAUD/LEGIT change the Taka saved calculation? | Scoring | Affects consequences. | Not specified; compute from official decisions, do not invent. |
| UQ-18 | What happens to an HTTP request that exceeds the 8 s limit after partial processing? | Reliability | Could corrupt state. | Abort before commit; no money effect; return a non-200 error if possible. |
| UQ-19 | Is a single service instance required, or may multiple instances share a database? | Deployment | Affects concurrency and ordering. | Single instance or shared-store coordination; document the choice. |
| UQ-20 | How long must state be retained after `SESSION_END`? | Deployment | Affects duplicates/late events. | Keep through the 48-hour evaluation window. |

---

## 16. Traceability Matrix (Requirement → Module → API/DB → Test)

| Requirement group | Primary architecture module | API/DB component | Test IDs | Acceptance criterion |
|---|---|---|---|---|
| REQ-API-001…012 | HTTP layer | `GET /health`, `POST /decide`; no auth | T-API-001…012 | Health 200; valid/invalid statuses exactly as specified; 8 s deadline. |
| REQ-SES-001…012 | Session manager | `sessions`, `accounts`, `customers`; all keys scoped by `session_id` | T-SES-001…012 | No state leakage; config loaded; ACK for start. |
| REQ-EVT-001…019 | Validation + event router | event schema; `events` payload JSON | T-EVT-001…019 | All required fields accepted; optional memo handled. |
| REQ-VAL-001…019 | Validation | error responses; `events`/`responses` | T-VAL-001…019 | Exact status + error code; 400 no state; 422 takes turn. |
| REQ-ORD-001…008 | Ordering/gap buffer | `next_seq`, pending buffer, `stale_seq` | T-ORD-001…008 | Events processed in seq order; bounded wait; stale late copy. |
| REQ-IDM-001…006 | Idempotency | unique `(session_id, seq)`; payload hash; stored response | T-IDM-001…006 | Duplicate returns exact first response; no double debit. |
| REQ-RUL-001…045 | Rule compiler/evaluator | `rulesets`, compiled rules cache | T-RUL-001…045 | Deterministic AST; priority/stop; 422 semantics; unresolved policies documented. |
| REQ-FACT-001…012 | Feature engine | history queries/indexes | T-FEAT-001…049 | Every feature matches its official definition. |
| REQ-PIPE-001…020 | Decision pipeline | accounts, holds, ledger, responses | T-PIPE-001…020 | Pipeline order and money effects exact. |
| REQ-HOLD-001…011 | Hold manager | `holds`, `hold_capacity_usage` | T-HOLD-001…011 | Capacity by Dhaka hour; only final holds; no return. |
| REQ-VERD-001…011 | Verdict manager | `holds`, `confirmed_fraud_payees`, ledger | T-VERD-001…011 | Release/capture/credit; payee reputation. |
| REQ-FRZ-001…004 | Freeze manager | `accounts.frozen`, `actions` | T-FRZ-001…004 | Freeze persists; later money-out declined; incoming credited. |
| REQ-RESP-001…015 | Response builder | response JSON; facts projection | T-RESP-001…015 | Exact fields; non-money ACK; facts scope. |
| REQ-SCO-001…012 | Scoring/strategy | — | T-SCORE-001…012 | Correctness first; no invented fraud checks. |
| REQ-SUB-001…005 | Deployment | public HTTPS, repo, video | T-DEP-001…005 | Service reachable; submission complete before 10 PM. |
| REQ-NFR-001…012 | Reliability/security | DB, health, monitoring | T-NFR-001…012 | 48 h uptime; 8 s/90 s; ~30 bursts. |

Detailed tests are in [`TESTING_AND_VALIDATION_PLAN.md`](TESTING_AND_VALIDATION_PLAN.md).

---

## 17. Acceptance Criteria Summary

The implementation is acceptable only when all of the following hold:

1. `GET /health` returns 200 `{"status":"ok"}` within 90 s of first call.
2. `POST /decide` returns exactly one JSON response per valid event within 8 s.
3. Every event type is accepted with its required fields; `memo` may be absent/null.
4. Every 400/409/422 condition returns the exact status and error code, with the documented state effect.
5. Sessions are fully isolated; multiple sessions run concurrently.
6. Events are processed in `seq` order despite out-of-order delivery; gaps are bounded by `gap_timeout_ms`; late copies after give-up return `STALE_SEQ`.
7. Duplicates return the exact first response and never double-apply money.
8. The live ruleset is compiled deterministically from English using only the keyword table and desk conventions.
9. Rule priority, tie-break, enabled, stop, default, freeze, and all operators behave exactly as specified.
10. All 49 features and 8 built-in facts are computed exactly, with missing values represented as null in `facts`.
11. The decision pipeline executes in the documented order, including hold-capacity conversion and freeze.
12. HOLD capacity is counted per Dhaka hour of the held event and never returns.
13. Analyst verdicts release/capture only open HOLDs; FRAUD on a TRANSFER marks the payee.
14. FREEZE is irreversible and affects only later money-out events.
15. `balance_after`, `matched_rules`, `reason_codes`, `actions`, `facts`, and `explanation` follow the response schema.
16. No invented fraud checks, no hardcoded Night 0 answers, no external model at request time.
17. The service survives the 48-hour evaluation window at the expected load.
18. All unresolved questions in §15.3 are either confirmed against official materials or explicitly implemented with a documented recommendation.

---

## 18. Verification Log for This Document

- [x] Read all 17 pages of PS.
- [x] Read all 16 pages of RL.
- [x] Extracted every event type and required field.
- [x] Extracted every error code and status.
- [x] Extracted every reason code.
- [x] Extracted every operator and fact kind.
- [x] Extracted all 49 features.
- [x] Extracted the decision pipeline and money mechanics.
- [x] Extracted HOLD, verdict, and FREEZE behaviour.
- [x] Extracted scoring, timing, and submission requirements.
- [x] Recorded missing materials.
- [x] Recorded unresolved questions and recommendations.
- [x] No application source code created or modified.
- [x] No dependencies installed.
