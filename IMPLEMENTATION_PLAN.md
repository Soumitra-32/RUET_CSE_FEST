# Night Watch: implementation plan and build log

RUET CSE Fest 2K27 · BYTE CITY AI Hackathon · Mission 01 (online preliminary)
Build window 10 Dec 2026, 6:00 PM to 10:00 PM (BST). Submissions lock at 10:00 PM.

> **Status:** implemented and tested. Night 0 replay: **46/46 checks**. Unit, compiler and engine tests: **116/116**.
> HTTP load test: 600 requests, 0 errors, p99 under 50 ms.
> What's left for you: **deploy, run the replay against the public URL, submit** (Section 9).

---

## 1. What we are building

One HTTPS service with two endpoints:

| Method | Path | Behaviour |
|---|---|---|
| GET | `/health` | `200 {"status":"ok"}` |
| POST | `/decide` | one event in, one JSON decision out, synchronously, in under 8 s |

The grader streams many small "nights" (sessions) at the service, several at once, with messy delivery
(out of order, duplicated, late, lost). For every event we must return the one correct answer.

### Score map (where the 100 marks come from) and how we win each part

| Dimension | Marks | How we secure it |
|---|---|---|
| Facts & features | 18 | One declarative `FeatureSpec` per keyword-table row (`app/keywords.py`), computed by one generic engine (`app/features.py`). Window `[t-W, t]` with both ends included, strict-type distinct counts, "current event counts" flags, missing vs 0. |
| Rule engine | 14 | English → compiled rule (`app/rulecompiler.py`), strict evaluator (`app/evaluator.py`). Priority, then id codepoint order; `stop`; `enabled:false` skipped; missing/type-mismatch leaves are false (and `not` flips them). |
| Concurrency | 12 | One asyncio process; **each session has one drain task that processes events strictly in seq order**, so balances cannot race. |
| Out-of-order | 12 | Pending buffer per session; gap timeout = `config.gap_timeout_ms` (1500 ms) measured from the first waiting arrival; lost seqs are given up, late copies get `409 STALE_SEQ`. |
| Consequences (Taka) | 12 | Apply the official rules *exactly*. No home-made fraud checks (Rule Language §1.6 "Street tip"). |
| Ledger | 10 | Available balance = opening + credits − approved debits − open holds. INTERNAL credits the receiver on APPROVE, or on LEGIT for a hold. |
| Idempotency | 9 | Response stored per seq with a payload fingerprint (ignoring `received_at`). A duplicate gets the identical stored answer, even after a rules change. A different payload gets `409 PAYLOAD_MISMATCH`. |
| Validation | 7 | `app/validation.py`: MALFORMED_JSON, MISSING_FIELD (absent or null), INVALID_FIELD (bool≠int, non-positive amount, bad enum or timestamp), UNKNOWN_TYPE, UNKNOWN_SESSION, UNKNOWN_ACCOUNT. Invalid events change no state and don't take a seq turn. |
| Isolation | 6 | All state keyed by `session_id`; nothing shared between nights. |

Tie-breakers: total Taka saved (falls out of correctness), then the explanation video (Section 10).

---

## 2. Architecture

```
            HTTP (uvicorn, 1 worker)
                    │
          app/server.py  (raw ASGI, no framework)
   parse JSON → validate → session lookup → account checks
                    │
          app/session.py  Session.submit(ev)
   ┌─ stored seq?  → same response / 409 PAYLOAD_MISMATCH
   ├─ given-up seq → 409 STALE_SEQ
   ├─ pending dup  → await the same future
   └─ new          → pending[seq] → drain task (one per session)
                    │  strictly seq order; waits ≤ gap_timeout for holes
          _process(ev)
   SESSION_START / RULES_UPDATE → compile ruleset (rulecompiler)
   money in   → credit, APPROVE [NONE]
   money out  → pipeline steps 2–7 (frozen → funds → rules → hold cap → freeze → apply)
   verdict    → release / capture / confirm fraudulent payee
   every processed event → history (feeds features)
```

### Files

| File | Responsibility |
|---|---|
| `app/server.py` | ASGI app, `/health`, `/decide`, error envelope, never crashes |
| `app/validation.py` | Structural validation per event type (Problem Statement §7, §8.4) |
| `app/session.py` | Ordering, idempotency, gap timeout, ledger, holds, freezes, verdicts, the decision pipeline (§10.2) |
| `app/keywords.py` | The whole keyword table as data: features, built-ins, event fields, enums |
| `app/features.py` | Generic feature engine + built-in facts |
| `app/evaluator.py` | Strict condition evaluation (§1.3, §1.4) and fact collection |
| `app/rulecompiler.py` | Spoken English → compiled rule (deterministic, cached) |
| `app/llm.py` | Optional LLM fallback (off unless an API key is set) |
| `tests/replay.py` | Replays a Night file against any base URL and grades it like the grader |
| `tests/test_compiler.py`, `tests/test_phrasings.py` | 108 rule phrasings → exact compiled rules |
| `tests/test_engine.py` | Validation, duplicates, gaps, rush hour, hold capacity, freeze, verdicts, INTERNAL |
| `tests/loadtest.py` | 20 parallel nights × 30-request rush over HTTP |

---

## 3. The decision pipeline (exactly as §10.2)

For every valid, new money event:

1. **Money in** (`SALARY_CREDIT`, `REMITTANCE_IN`): credit (even if frozen) → `APPROVE ["NONE"]`, no rules.
2. **Frozen** → `DECLINE ["ACCOUNT_FROZEN"]`, `matched_rules: []`, `actions: []`, `facts: {}`.
3. **Funds**: available < amount → `DECLINE ["INSUFFICIENT_FUNDS"]`.
4. **Rules**: evaluate enabled rules sorted by `(priority, id)`; collect matches; stop after a matching `stop` rule.
   * no match → `default.decision`, `[default.reason]`
   * matches → decision = most severe (DECLINE > HOLD > APPROVE); reason_codes = matched reasons in
     evaluation order, de-duplicated, `NONE` dropped unless it is the only one.
5. **Hold capacity**: HOLD with the Dhaka-hour bucket (`ts[:13]`) full → `APPROVE ["HOLD_CAPACITY_EXCEEDED"]`,
   `matched_rules` unchanged. Only final HOLDs use capacity; it never comes back within the hour.
6. **Freeze**: final DECLINE and any matched DECLINE rule has freeze → `actions:[FREEZE]`, account frozen for the night.
7. **Apply + store**: APPROVE debits (and credits an INTERNAL receiver); HOLD reserves; DECLINE does nothing.
   `balance_after` = available balance of `account_id`; response stored under its seq.

`facts` = every built-in fact and feature read by **any enabled rule** of the live ruleset (not `event.*`,
not undefined names), computed for this event, `null` when missing. Steps 2 and 3 send `facts: {}`.

Non-money events always get `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`.

### Analyst verdicts (§10.4)
* The stored decision was HOLD and the hold is still open: FRAUD releases the reservation; LEGIT captures it
  (and credits the INTERNAL receiver).
* A FRAUD verdict on any processed TRANSFER (whatever we decided) adds its payee to `confirmed_fraud`.
* Anything else (not a hold, already resolved, never processed, given up, future): no money effect.

---

## 4. Ordering, duplicates and timing

* `next_seq` per session; the drain task only ever processes `pending[next_seq]`.
* Blocked on a hole: deadline = earliest arrival among waiting events + `gap_timeout_ms`.
  At the deadline every missing seq below the lowest waiting seq is **given up** and processing continues.
  An ooo wave staggers by at most 100 ms, so real stragglers arrive long before 1.5 s.
* A given-up seq that arrives later (at least 4 s later, per spec) → `409 STALE_SEQ`.
* A duplicate of a processed seq → the stored `(status, body)`, byte-identical, even after a RULES_UPDATE.
* A duplicate of a still-pending seq → awaits the same future.
* Fingerprint = canonical JSON of the event **without `received_at`** (a re-delivery may carry a new receive time).
* 400s are answered before ordering and never stored, so they never take a seq's turn.

---

## 5. The rule compiler (the hard part)

The desk speaks every rule in English under strict conventions (Rule Language §1.7). The compiler is
**deterministic, sub-millisecond and cached by text**. A 422 is never the expected answer, so we never send one:
a rule that cannot be parsed is dropped instead of losing the whole ruleset.

1. **Normalise**: NFC, curly quotes → straight, quoted literals lifted into `__qN__` (exact case kept),
   parentheticals lifted into `__pN__` (they carry "(transfers, MFS cash-outs, card payments or bill payments)").
2. **Outcome**: decision word (`decline/hold/approve`), reason phrase, `freeze the account`,
   stop (`… further rules`) vs continue (`keep checking the rest`).
3. **Isolate the condition**: cut the outcome spans out, split into sentences, keep the main chunk, strip glue
   (`if`, `when`, `then`, `once that matches`).
4. **Protect** pieces that contain and/or but are not boolean connectives: value lists after
   `one of / none of / any of these` → `__lN__`; `N or more/less` → `or-more`; type lists
   ("transfers or MFS cash-outs") and "city or district".
5. **Boolean structure** (depth-aware for `both … and …` / `either … or …`):
   `it is not the case that …` → not; `both/either`; list intros ending in a colon
   ("three things come together:", "all of these:", "any one of these:") → all/any with the item count checked;
   otherwise a top-level split on `and`, then `or`. Empty groups follow the desk's fixed wording.
6. **Leaf** = comparator + value, then subject → exactly one keyword:
   * comparators exactly per §1.7: `X or more`/`at least X` = gte, `more than X` = gt, `X or less`/`no more than X` = lte,
     `less than X` = lt; `is one of` / `is none of` / `contains any of these, ignoring case` / `is missing or null` /
     `is not equal to` / `something other than`; explicit types (`the number 1`, `the string "7000"`);
   * amount filters inside a feature phrase ("card payments **of 100 Taka or less**") are told apart from the leaf comparator;
   * the subject becomes a **semantic frame** (aggregate, event types, key, window, include-current, filter),
     matched against the declarative feature table. An undefined window (e.g. failed logins over 15 min)
     or an undefined thing (risk score) maps to an undefined fact, which reads as missing, as §1.6 item 5 requires;
   * built-ins and event fields by meaning (balance, Dhaka hour, home city, % of monthly average, new payee,
     days since first paid, confirmed fraudster, minutes since beneficiary add, segment, age band ("aged 60 or more" → `"60+"`),
     rail, entry mode, merchant, biller, memo, …).

**Verified:** all three Night 0 rule texts compile to the exact JSON in Rule Language §1.7, and 51 further
phrasings across every keyword compile exactly (`tests/test_compiler.py`).

**Optional LLM fallback** (`app/llm.py`): if `ANTHROPIC_API_KEY` (or `OPENAI_API_KEY`) is set, rules the parser
flags as low-confidence are re-translated by the model, validated against the keyword table, then cached.
Without a key, the parser result is used as-is. Recommendation: deploy without a key unless you test it.

---

## 6. Judgement calls (decisions the PDFs don't pin down)

| Question | Choice | Why |
|---|---|---|
| Several matched rules with different decisions | most severe wins (DECLINE > HOLD > APPROVE) | `stop` only makes sense if matches accumulate; the safest bank reading |
| reason_codes with several matches | matched reasons in evaluation order, de-duplicated, NONE dropped if others exist | "From the matched rules … Order matters." |
| Duplicate with a different `received_at` | still a duplicate | `received_at` is the network receive time; the event is the same |
| Uncompilable rule | dropped, rest of ruleset kept, ACK | a 422 is never the expected answer and would discard every rule |
| `txn.geo_is_home` on card/bill events | missing | the spec says the fact exists only on events that carry a geo |

If the grader's behaviour turns out different on any of these, each one is a one-line change in `session.py`.

---

## 7. Testing (all done, re-run before submitting)

```bash
pip install uvicorn pytest
python -m pytest -q tests/                      # 116 tests
uvicorn app.server:app --port 8000 &            # local server
python tests/replay.py http://127.0.0.1:8000    # Night 0 → 46/46
python tests/loadtest.py http://127.0.0.1:8000 # concurrency + latency
```
After deploying, run the replay and the load test against the **public HTTPS URL**.

---

## 8. Performance and reliability

* Raw ASGI and uvicorn only. No framework, no database: everything is in memory, so there is no I/O on the hot path.
* p50 16 ms, p99 under 50 ms locally under 20 concurrent nights × 30-request bursts.
* Every exception is caught per event; a crash can never kill a night or the process.
* Idle sessions are garbage-collected after 6 h (never while they still have pending events).
* **Exactly one worker process.** State is per process, so several workers would split a night across processes.

---

## 9. Deploy and submit checklist (do this next)

1. `git init && git add . && git commit -m "Night Watch"`, then push to a **public** GitHub repo
   (or share it with the organiser account).
2. Deploy, any of these:
   * **Render**: New → Blueprint → pick the repo (uses `render.yaml` + `Dockerfile`). Free plan works; the grader allows a 90 s cold start.
   * **Railway / Koyeb / Fly.io**: deploy the `Dockerfile`; set nothing (PORT is read from the environment).
   * **A VPS**: `pip install uvicorn && uvicorn app.server:app --host 0.0.0.0 --port 8000 --workers 1` behind HTTPS (Caddy).
3. Check: `curl https://<url>/health` → `{"status":"ok"}`.
4. `python tests/replay.py https://<url>` → 46/46. `python tests/loadtest.py https://<url>`.
5. **Keep it awake for 48 h** (until 12 Dec, 10:00 PM). On Render free, instances sleep after 15 min idle:
   add a free uptime pinger (UptimeRobot / cron-job.org) hitting `/health` every 5 min, or use a paid tier.
   A restart wipes in-memory nights, so **don't redeploy during the evaluation window**.
6. Submit the base URL (no trailing slash), the GitHub repo and the video before **10:00 PM**.

---

## 10. Explanation video (tie-breaker): suggested 3-minute outline

1. (20 s) The problem: real-time rule engine, spoken rules, messy delivery, real money.
2. (40 s) Architecture diagram (Section 2): one ordered drain per night means zero races by construction.
3. (50 s) The compiler: show a Night 0 text turning into the exact JSON from §1.7; the semantic-frame
   lookup against the keyword table; undefined things read as missing.
4. (30 s) Ledger and pipeline: holds, capacity per Dhaka hour, freeze, verdicts, INTERNAL credits.
5. (20 s) Robustness: gap timeout, STALE_SEQ, byte-identical duplicates, never a 422.
6. (20 s) Proof: run `pytest` (116 green), `replay.py` (46/46), load test (p99 under 50 ms).

---

## 11. For other LLMs and agents working on this repo

* **graphify** (knowledge graph for AI assistants): run `powershell -ExecutionPolicy Bypass -File scripts\setup_graphify.ps1`
  in the VS Code terminal, then type `/graphify .` in your assistant. It creates `graphify-out/` (GRAPH_REPORT.md,
  graph.json, graph.html). Commit that folder so any LLM can navigate the code through the graph.
  (It could not be installed from the build sandbox because PyPI was blocked there.)
* `scripts/run_local.ps1` installs the dependencies, runs the tests, starts the server and replays Night 0 in one go.
* Read `AGENTS.md` first, then this file. `graphify-out/` (if present) holds a knowledge graph of the code.
* Never add fraud logic of your own. Only the live ruleset decides.
* Any change: run `python -m pytest -q tests/` and `python tests/replay.py` before committing.
