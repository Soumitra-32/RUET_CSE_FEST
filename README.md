# Night Watch: real-time fraud rule engine for Byte City Bank

**RUET CSE Fest 2K27 · BYTE CITY AI Hackathon · Mission 01 (online preliminary, 10 December 2026)**

Night Watch is one HTTPS service that receives each night's out-of-order stream of bank events,
keeps an exact ledger, turns the risk desk's spoken English rules into exact rules on the fly, and
returns the one correct decision for every event.

| Submission item (Problem Statement §13) | Value |
|---|---|
| Base URL of the deployed service | `https://<your-service>.onrender.com` *(fill in before submitting)* |
| GitHub repository | https://github.com/Soumitra-32/RUET_CSE_FEST |
| Explanation video | `<video link>` *(fill in before submitting)* |
| Team | `<team name>`: Soumitra, Nur Mohammad |

---

## Contents
1. [API](#1-api)
2. [How it works](#2-how-it-works)
3. [Compliance with the rulebook](#3-compliance-with-the-rulebook)
4. [Results](#4-results)
5. [Run locally](#5-run-locally)
6. [Tests](#6-tests)
7. [Deployment and the 48-hour window](#7-deployment-and-the-48-hour-window)
8. [Configuration](#8-configuration)
9. [Project layout](#9-project-layout)
10. [Design decisions where the spec is silent](#10-design-decisions-where-the-spec-is-silent)
11. [Known limitations](#11-known-limitations)
12. [Documentation](#12-documentation)

---

## 1. API

| Method | Path | Response |
|---|---|---|
| `GET` | `/health` | `200 {"status":"ok"}` |
| `POST` | `/decide` | `200` decision, or `400` / `409 {"error": code}` |

Example decision (Night 0, seq 6):
```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-ATO-03"],
  "actions": [],
  "balance_after": 65000,
  "facts": {"f.mins_since_sim_swap": 15, "counterparty.is_new": true,
            "f.out_count_10m": 0, "f.failed_logins_45m": 2},
  "explanation": "HOLD by R-ATO-03 (ACCOUNT_TAKEOVER); facts: ..."
}
```
Non-money events always get `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`.

Error codes (§8.4): `400` MALFORMED_JSON · MISSING_FIELD · INVALID_FIELD · UNKNOWN_TYPE · UNKNOWN_SESSION · UNKNOWN_ACCOUNT,
`409` STALE_SEQ · PAYLOAD_MISMATCH.

## 2. How it works

```mermaid
flowchart LR
    G["Grader"] -- "POST /decide" --> SV["server.py"]
    SV --> VA["validation.py<br/>400 checks"]
    VA --> SE["session.py<br/>order · duplicates · ledger · holds · freeze"]
    SE --> RC["rulecompiler.py<br/>English → rule JSON (cached)"]
    RC -. "unsure rules only" .-> LLM["llm.py<br/>optional"]
    SE --> EV["evaluator.py"] --> FE["features.py<br/>facts from history"]
    SE -- "JSON decision" --> G
```

- **One process, one worker, state in memory.** Every night (`session_id`) has its own `Session`.
- **Ordering:** a pending buffer per night; a missing seq is waited for at most `gap_timeout_ms`
  (1500 ms) from the earliest waiting arrival, then given up (late copy → `409 STALE_SEQ`).
- **Race-free ledger:** one drain task per night processes events strictly in seq order.
- **Duplicates:** the stored response is returned verbatim (payload compared without `received_at`);
  a different payload for the same seq gets `409 PAYLOAD_MISMATCH`. A `400` never changes state.
- **Pipeline (§10.2):** money in → frozen → insufficient funds → rule engine → hold capacity per Dhaka
  hour → freeze → apply and store. Analyst verdicts release or capture open holds (§10.4).
- **Rules:** a deterministic parser maps each phrase of the English text to a keyword of the table
  (49 features + built-in facts), builds `all / any / not` conditions, and caches the result by text.
  An optional LLM is consulted only for low-confidence rules; any failure falls back to the parser.
- **Features** are generic declarations (aggregate, event types, key, window, include-current, filter)
  computed over the night's history with the exact window and "missing" semantics of Rule Language §1.6.

A walkthrough with all diagrams: [`docs/TEAM_GUIDE.md`](docs/TEAM_GUIDE.md).

## 3. Compliance with the rulebook

| Requirement | Where it is met |
|---|---|
| `GET /health` ready within 90 s (§12) | No warm-up work; Docker image starts in seconds |
| Every `/decide` answered within 8 s (§12) | Gap wait ≤ 1.5 s; LLM budget capped by `LLM_TIMEOUT_S` |
| Bursts of ~30 requests, several nights at once (§12) | Async per-night drain tasks; load test below |
| Uptime for the 48-hour window (§12) | One worker, health check, `autoDeploy: false`, external pinger |
| Rule order: lower priority first, ties by id; stop flag (Rule Language §1.2) | `app/session.py` |
| Facts echo every fact enabled rules read, `null` when missing (§8.2) | `app/evaluator.py`, `app/features.py` |
| Only the live rules decide; no own fraud checks (Rule Language "Street tip") | No heuristics anywhere in `app/` |
| No redeploys or commits after 10:00 PM (§4) | Final push and deploy before 10:00 PM; nothing after |

## 4. Results

Measured locally on the final code:

| Check | Result |
|---|---|
| Night 0 replay (official file) | **46/46** |
| Self-built Night 1 (hand-computed answers) | 583/583 |
| Self-built test night | 54/54 |
| pytest (compiler, phrasings, phrase dictionary, engine) | 567 passed, 20 known gaps marked `xfail` |
| Spec-cited edge cases (`tests/edge_cases.py`) | 88/88 |
| Load: 20 parallel nights × 30-request bursts | 0 errors, p99 < 80 ms, all balances exact |

## 5. Run locally
Requires Python 3.10+.
```bash
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.server:app --host 0.0.0.0 --port 8000 --workers 1
```
Windows shortcut: `scripts\run_local.ps1` (installs, tests, starts, replays Night 0).
Docker: `docker build -t night-watch . && docker run -p 8000:8000 night-watch`.

## 6. Tests
```bash
python -m pytest -q tests/
python tests/replay.py http://127.0.0.1:8000 tests/fixtures/Night_Watch_Night_0.json
python tests/loadtest.py http://127.0.0.1:8000
python tests/edge_cases.py http://127.0.0.1:8000        # writes docs/reports/EDGE_CASE_REPORT.md
python tests/blackbox/run_demo.py --base http://127.0.0.1:8000
python tests/check_llm.py                               # checks LLM settings; never prints the key
```
Postman: import `tests/NightWatch.postman_collection.json` and set `baseUrl`.
Out-of-order cases need near-simultaneous requests, so use `replay.py` for those.

## 7. Deployment and the 48-hour window
1. Render → **New → Blueprint** → this repository (`render.yaml`: Docker, free plan, health check `/health`).
2. Optional LLM: enter `OPENAI_API_KEY` and `OPENAI_MODEL` in the Render dashboard. Never commit keys.
3. Verify the public URL: `python tests/replay.py https://<your-service>.onrender.com` → 46/46.
4. Add an uptime monitor (e.g. UptimeRobot) on `/health` every 5 minutes, so the free instance never sleeps.
5. **Do not redeploy or push after 10:00 PM on 10 December.** A restart wipes in-memory nights, and the
   rulebook forbids changes after the deadline. `autoDeploy` is off for this reason.

Submit the base URL **without a trailing slash**.

## 8. Configuration
All optional. Copy `.env.example`; never commit `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL` | unset | LLM provider 1 (any OpenAI-compatible API, e.g. Cerebras) |
| `OPENAI_API_KEY_n`, `OPENAI_BASE_URL_n`, `OPENAI_MODEL_n` (n = 2…5) | unset | fallback providers, tried in order |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | unset | optional provider, tried first |
| `LLM_TIMEOUT_S` | `5.5` (recommended `3`) | total LLM budget per rule |
| `LOG_LEVEL` | `WARNING` | logging level |
| `PORT` | `8000` | port inside Docker |

Without any key, the service runs fully on the deterministic parser.

## 9. Project layout
```
app/
  server.py            ASGI entry: /health, /decide
  validation.py        event schema → 400 error codes
  session.py           per-night state, ordering, duplicates, ledger, holds, freeze, pipeline
  keywords.py          the keyword table as data
  features.py          features and built-in facts over history
  evaluator.py         strict all / any / not evaluation
  rulecompiler.py      English rule text → {when, decision, reason, freeze, stop}
  llm.py               optional LLM fallback with provider chain
  phrase_dictionary.py test data: accepted wordings per keyword (not used at runtime)
tests/                 pytest suites, replay, load test, edge cases, black-box harness, Postman, fixtures
docs/                  team guide, implementation plan, requirements, architecture, reports
scripts/               run_local.ps1, graphify setup
Dockerfile · render.yaml · Procfile · requirements.txt · requirements-dev.txt · .env.example
```

## 10. Design decisions where the spec is silent
- **Several matching rules:** the most severe decision wins (DECLINE > HOLD > APPROVE).
  `reason_codes` and `matched_rules` follow evaluation order; repeated reasons are removed and `NONE`
  is dropped when another reason exists.
- **Duplicate detection** compares the whole event except `received_at`.
- **Unmappable phrase** inside a rule reads as a missing fact (false); the rest of the rule still runs.

## 11. Known limitations
- State is in memory: a process restart loses open nights (mitigated by no redeploys and a pinger).
- The parser is tested on 500+ phrasings in the official style, but hidden nights may use new wordings.
- Features scan the night's history per event (≈3 ms/event at 1000 events), which is fine for contest sizes.

## 12. Documentation
- [`docs/TEAM_GUIDE.md`](docs/TEAM_GUIDE.md): walkthrough with diagrams and the video talk script (PDF: `docs/Night_Watch_Team_Guide.pdf`, kept locally)
- [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md): design and plan
- [`docs/OFFICIAL_REQUIREMENTS.md`](docs/OFFICIAL_REQUIREMENTS.md), [`docs/SYSTEM_ARCHITECTURE.md`](docs/SYSTEM_ARCHITECTURE.md)
- [`docs/reports/`](docs/reports/): generated test and coverage reports
- [`AGENTS.md`](AGENTS.md): code map for LLMs and agents

The competition PDFs (Problem Statement, Rule Language) belong to the organizers and are not
redistributed here.
