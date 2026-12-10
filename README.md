# Night Watch — Real-Time Fraud Rule Engine for Byte City Bank
RUET CSE Fest 2K27 · BYTE CITY AI Hackathon · Mission 01 (Online Preliminary, 10 December 2026).

One HTTPS service that: puts each night's out-of-order event stream back in order → keeps an exact ledger → compiles the risk desk's spoken English rules into exact rules → returns the one correct, explained decision for every event.

| Submission item | Value |
|---|---|
| Base URL | `https://<your-service>.onrender.com` *(fill in; no trailing slash)* |
| Repository | https://github.com/Soumitra-32/RUET_CSE_FEST |
| Explanation video | `<video link>` *(fill in)* |
| Team | `<team name>` |

## Architecture
```
POST /decide ──▶ validation ──▶ per-night Session ──▶ rule engine ──▶ pipeline §10.2 ──▶ stored response
  (one event)    (400 codes,     (seq buffer,          (compiled        (frozen → funds →
                  no state        1500 ms gap,          English rules,   rules → hold capacity →
                  change)         duplicates/409)       facts/features)  freeze → apply)
                                                            │
             English rule text ──▶ deterministic compiler ──┤──▶ cached rule JSON {when, then, stop}
                                   (low confidence only) ──▶ optional LLM chain ──▶ keyword-table check
                                   LLM error │ timeout │ invalid output ──────────▶ parser result kept
```

**Ordering (Out-of-order 12, Concurrency 12, Idempotency 9):** `app/session.py` keeps one `Session` per `session_id` with a pending buffer. Events run strictly in seq order on one drain task per night, so balances can never race. A missing seq is waited for at most `gap_timeout_ms` (1500 ms, counted from the earliest waiting arrival), then given up; a late copy gets `409 STALE_SEQ`. A duplicate gets its stored response verbatim (payload compared without `received_at`); the same seq with a different payload gets `409 PAYLOAD_MISMATCH`.

**Validation (Validation 7):** `app/validation.py` returns `400` `MALFORMED_JSON` / `MISSING_FIELD` / `INVALID_FIELD` / `UNKNOWN_TYPE` / `UNKNOWN_SESSION` / `UNKNOWN_ACCOUNT`. An invalid event changes no state and never takes a seq's turn.

**Rule compiler (Rule engine 14):** `app/rulecompiler.py` normalises the text, protects quoted values and lists, extracts the outcome (decision, reason, freeze, stop), isolates the condition, splits `both / either / all of these / any one of these / it is not the case that`, and maps each phrase onto a keyword of the official table. Results are cached by text. A phrase that matches no keyword reads as a missing fact, as Rule Language §1.6 requires; the rest of the rule still runs. Rules run by priority (ties by id); a matching stop rule ends evaluation.

**LLM (optional, never required):** `app/llm.py` is consulted only for rules the parser is not confident about. Providers are tried in order (Anthropic if set, then up to five OpenAI-compatible providers such as Cerebras); a provider that rate-limits or fails rests and the next is tried, all inside one `LLM_TIMEOUT_S` budget. LLM output is untrusted until it passes the keyword-table check; on any failure the parser's result is used, so the service never crashes or stalls on a provider.

**Features and facts (Facts & features 18):** `app/keywords.py` declares all 49 features (aggregate, event types, key, window, include-current, filter); `app/features.py` computes them over the night's history with windows `[t − W, t]`, floored minutes, strict JSON types (`true ≠ 1`) and `null` when the current event has no value at the key. Responses echo every fact the enabled rules read.

**Pipeline and ledger (Consequences 12, Ledger 10, Isolation 6):** money in → frozen → insufficient funds → rules → hold capacity per Dhaka hour → freeze → apply and store. Analyst verdicts release or capture open holds; a FRAUD verdict on a transfer marks its payee as confirmed fraud. No home-made fraud checks: only the live ruleset decides.

## Tech / tooling used
| Layer | Tool | Why |
|---|---|---|
| Runtime/API | Python 3.10+, raw ASGI on `uvicorn` (single worker) | One dependency, fast cold start, in-memory state per night |
| Concurrency | `asyncio` (one drain task per night) | Strict seq order and race-free balances without locks or a database |
| Rule compiler | Hand-written deterministic parser + keyword table as data | Exact, repeatable, no quota; works with no API key |
| LLM (optional) | OpenAI-compatible chain (e.g. Cerebras) / Anthropic via stdlib `urllib` | Second opinion for low-confidence rules only; validated, time-boxed |
| Config | Environment variables, `.env.example` | Keys never committed; names documented |
| Deploy (live) | Render free web service, Docker runtime | `render.yaml` with `/health` check, `autoDeploy: false` |
| Container | `Dockerfile` (`python:3.12-slim`) | Same image locally and on Render; binds `0.0.0.0:$PORT` |
| Tests | `pytest`, `tests/replay.py`, `tests/loadtest.py` | Unit tests, official Night 0 replay, parallel-night load |

## Project structure
```
.
├── app/
│   ├── server.py         # ASGI entry: GET /health, POST /decide, error responses
│   ├── validation.py     # Request schema checks → 400 error codes
│   ├── session.py        # Per-night state: seq buffer, gap timeout, duplicates, ledger, holds, freeze, pipeline §10.2
│   ├── rulecompiler.py   # English rule text → {when, decision, reason, freeze, stop}, cached
│   ├── llm.py            # Optional LLM provider chain with cool-downs and one time budget
│   ├── evaluator.py      # Strict all / any / not and operator evaluation
│   ├── features.py       # Features and built-in facts over the night's history
│   └── keywords.py       # The official keyword table as data (49 features, built-ins, enums)
├── tests/
│   ├── test_compiler.py  # Rule text → rule JSON cases, incl. Night 0 rules
│   ├── test_phrasings.py # Official-style wordings (Rule Language §1.7)
│   ├── test_engine.py    # Ordering, duplicates, ledger, holds, verdicts, freeze
│   ├── replay.py         # Replays a Night file against a URL and grades every field like the judge
│   ├── loadtest.py       # Parallel nights with request bursts; checks final balances
│   └── fixtures/Night_Watch_Night_0.json   # Organizer practice night (test fixture)
├── scripts/run_local.ps1 # Windows: install, test, start, replay Night 0
├── Dockerfile            # python:3.12-slim, one uvicorn worker, no baked secrets
├── render.yaml           # Render web service (Docker, /health check, env names, autoDeploy off)
├── Procfile              # Start command for Procfile-based hosts
├── requirements.txt      # uvicorn
├── requirements-dev.txt  # pytest
└── .env.example          # All variable names (never commit .env)
```

## Quickstart (clean environment)
Prerequisites: Python ≥ 3.10 (`python --version`), pip, curl. No database or other runtime is needed.

```bash
git clone https://github.com/Soumitra-32/RUET_CSE_FEST
cd RUET_CSE_FEST
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.server:app --host 0.0.0.0 --port 8000 --workers 1
```
Notes:
- The service runs fully without any API key (deterministic parser). Keys only enable the optional LLM second opinion.
- If port 8000 is taken, use `--port 18000` and replace 8000 below.
- Always run **one** worker: night state lives in process memory.

Health:
```bash
curl http://localhost:8000/health
# {"status": "ok"}
```

Decide — send the official Night 0 events in seq order (copy-paste runnable, from the repo root):
```bash
python -c "
import json, urllib.request as u
d = json.load(open('tests/fixtures/Night_Watch_Night_0.json'))['deliveries']
for x in sorted(d, key=lambda x: x['event']['seq']):
    r = u.Request('http://localhost:8000/decide', json.dumps(x['event']).encode(), {'Content-Type': 'application/json'})
    b = json.load(u.urlopen(r))
    print(x['event']['seq'], x['event']['type'], b['decision'], b['reason_codes'], b['matched_rules'], b.get('balance_after', ''))
"
# Expected seq 6: TRANSFER HOLD ['ACCOUNT_TAKEOVER'] ['R-ATO-03'] 65000; every other seq: ACK
```

Error example:
```bash
curl -s -X POST http://localhost:8000/decide -H 'Content-Type: application/json' -d '{"session_id":"S-x"'
# {"error": "MALFORMED_JSON"}   (HTTP 400)
```

Tests (start the server first for replay and load):
```bash
python -m pytest -q tests/                                   # 120 passed
python tests/replay.py http://localhost:8000                 # Night 0: 46/46 checks passed
python tests/loadtest.py http://localhost:8000               # 20 nights × 30-request bursts: errors=0, balances equal
# against the deployed service:
python tests/replay.py https://<your-service>.onrender.com
```
`replay.py` uses a fresh session id each run, sends out-of-order waves concurrently (50 ms stagger) like the judge, and grades status, decision, reason_codes, matched_rules, actions, balance_after and every fact.

## Deploying to Render (free plan)
`render.yaml` already describes the service:
1. Render Dashboard → **New → Blueprint** → connect this repository (Docker runtime, health check `/health`).
2. Environment tab (optional): add `OPENAI_API_KEY` and `OPENAI_MODEL` as secret values; `OPENAI_BASE_URL` (Cerebras) and `LLM_TIMEOUT_S=3` are prefilled.
3. Deploy, then verify from outside your network:
   ```bash
   curl https://<your-service>.onrender.com/health
   python tests/replay.py https://<your-service>.onrender.com     # expect 46/46
   ```
4. Free services sleep after ~15 min idle — ping `GET /health` every 5 minutes (e.g. UptimeRobot) through the whole 48-hour evaluation window.
5. `autoDeploy` is off. Do not redeploy or push after 10:00 PM on 10 December: a restart wipes in-memory nights, and the rulebook forbids changes after the deadline.

## Docker fallback
```bash
docker build -t night-watch:1.0.0 .
docker run --rm -p 8000:8000 -e OPENAI_API_KEY=$OPENAI_API_KEY night-watch:1.0.0
curl http://localhost:8000/health
```
The image contains no secrets; keys are injected with `-e` at run time. The port follows `$PORT` (default 8000).

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `Address already in use` on start | Port taken — run with `--port 18000` and use 18000 in URLs. |
| `No module named pytest` | Install dev requirements: `pip install -r requirements-dev.txt`. |
| `llm failed: …` in logs | Provider key/model/quota problem — intended degraded mode; the parser's result is used. Check `OPENAI_MODEL` against the provider's model list. |
| Postman shows `409 STALE_SEQ` for out-of-order cases | Postman sends one request at a time, so the 1500 ms gap expires. Correct behaviour; use `tests/replay.py` for concurrent waves. |
| Night state "disappears" | The process restarted (redeploy, crash or host restart). State is in memory by design — avoid redeploys during evaluation. |
| Slow first response on Render | Free-service cold start — keep the 5-minute `/health` ping running. |
| Wrong answers after starting with `--workers 2` | Nights are split across processes. Always use one worker. |

## Environment variables
| Name | Required | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | no | Key for LLM provider 1 (any OpenAI-compatible API, e.g. Cerebras) |
| `OPENAI_BASE_URL` | no (default `https://api.openai.com/v1`) | Provider 1 endpoint, e.g. `https://api.cerebras.ai/v1` |
| `OPENAI_MODEL` | no (default `gpt-4o-mini`) | Provider 1 model ID from the provider's model list |
| `OPENAI_API_KEY_n`, `OPENAI_BASE_URL_n`, `OPENAI_MODEL_n` | no | Fallback providers, n = 2…5, tried in order |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | no | Optional provider, tried first when set |
| `LLM_TIMEOUT_S` | no (default `5.5`, recommended `3`) | Total LLM budget per rule compile, keeping every `/decide` well under 8 s |
| `LOG_LEVEL` | no (default `WARNING`) | Logging level |
| `PORT` | no (default `8000`) | Port inside Docker; Render injects its own |

## Known limitations
- State is in memory: a process restart loses open nights (mitigated by one worker, no redeploys and an uptime pinger).
- When several rules match, the spec does not say how to combine them; we take the most severe decision (DECLINE > HOLD > APPROVE), with reason codes and matched rules in evaluation order.
- The parser is tested on the official-style wordings; an unseen wording that maps to no keyword reads as a missing fact (false) unless the optional LLM resolves it.
- Features scan the night's history per event (≈3 ms per event at 1,000 events) — ample for contest-sized nights.

## Submission checklist mapping
- `GET /health` → `{"status":"ok"}` within 90 s ✔ · `POST /decide` exact response schema (§8) ✔
- Every `/decide` answered within 8 s, including held-back events (gap ≤ 1.5 s, LLM time-boxed) ✔
- Out-of-order waves, duplicates, `409 STALE_SEQ` / `409 PAYLOAD_MISMATCH`, `400` codes with no state change ✔
- Rules compiled from English, run by priority with stop; facts echoed for every enabled rule, `null` when missing ✔
- Pipeline §10.2, hold capacity per Dhaka hour, freeze, analyst verdicts, exact `balance_after` ✔
- Only the live rules decide — no home-made fraud checks ✔
- Official Night 0 replay 46/46 · 120 tests · 20 parallel nights with 0 errors ✔
- No secrets in repo, logs or responses; `.env` git-ignored ✔
