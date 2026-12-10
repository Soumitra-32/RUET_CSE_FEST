# Night Watch: Byte City Bank real-time rule engine

RUET CSE Fest 2K27 · BYTE CITY AI Hackathon · Mission 01.

One HTTPS service that receives each night's out-of-order event stream, keeps an exact ledger,
turns the risk desk's spoken English rules into exact rules on the fly, and returns the one
correct decision for every event.

| Endpoint | Answer |
|---|---|
| `GET /health` | `{"status":"ok"}` |
| `POST /decide` | one JSON decision per event (Problem Statement §8) |

## Highlights
- **Pure Python 3.10+**, one runtime dependency (`uvicorn`), raw ASGI, in-memory state, **one worker**.
- **Exact ordering:** per-night pending buffer, 1500 ms gap timeout, verbatim duplicate replay,
  `409 STALE_SEQ` / `409 PAYLOAD_MISMATCH`; a `400` never changes state.
- **Race-free ledger:** one drain task per night processes events strictly in seq order.
- **Deterministic English → rule compiler** mapped onto the 49-feature keyword table; every rule
  is cached by its text. An optional LLM fallback (any OpenAI-compatible API, e.g. Cerebras, with
  up to 5 providers in a chain) is used only for rules the parser is unsure about, and any LLM
  failure falls back to the parser result.
- **Only the live rules decide.** No home-made fraud checks.

## Results (local)
| Check | Result |
|---|---|
| Night 0 replay (official) | 46/46 |
| Night 1 replay (self-built, hand-computed) | 583/583 |
| Test night 1 replay | 54/54 |
| pytest (compiler, phrasings, phrase dictionary, engine) | 567 passed, 20 known gaps (xfail) |
| Edge-case suite (`tests/edge_cases.py`) | 88/88 |
| Load test: 20 parallel nights × 30 requests | 0 errors, p99 < 80 ms |

## Run locally
```bash
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.server:app --host 0.0.0.0 --port 8000 --workers 1
```
Windows: `scripts\run_local.ps1` installs, tests, starts the server and replays Night 0.

## Test
```bash
python -m pytest -q tests/                                    # unit + phrasing tests
python tests/replay.py http://127.0.0.1:8000 tests/fixtures/Night_Watch_Night_0.json
python tests/loadtest.py http://127.0.0.1:8000                # parallel nights
python tests/edge_cases.py http://127.0.0.1:8000              # writes docs/reports/EDGE_CASE_REPORT.md
python tests/blackbox/run_demo.py --base http://127.0.0.1:8000
python tests/check_llm.py                                     # checks the LLM key/model, never prints the key
```
Postman: import `tests/NightWatch.postman_collection.json` and set `baseUrl`.

## Deploy (Render, free)
1. Push this repo to GitHub (public).
2. Render → New → Blueprint → pick the repo (`render.yaml`, Docker, health check `/health`).
3. Optional LLM: enter `OPENAI_API_KEY` and `OPENAI_MODEL` in the Render dashboard
   (see `.env.example`). **Never commit keys.**
4. Replay Night 0 against the public URL and expect 46/46.
5. Keep it awake (UptimeRobot on `/health` every 5 min). `autoDeploy` is off: **do not redeploy
   during the evaluation window**, because a restart wipes in-memory nights.

## Configuration
| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL` | unset | LLM provider 1 (OpenAI-compatible) |
| `OPENAI_API_KEY_2..5` (+ `_BASE_URL_n`, `_MODEL_n`) | unset | fallback providers |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | unset | optional, tried first |
| `LLM_TIMEOUT_S` | `5.5` (use `3`) | total LLM budget per rule |
| `LOG_LEVEL` | `WARNING` | logging |

## Layout
```
app/
  server.py          ASGI entry: /health, /decide, 400 handling
  validation.py      event schema checks → MALFORMED_JSON / MISSING_FIELD / INVALID_FIELD / UNKNOWN_TYPE
  session.py         per-night state: ordering, duplicates, gap timeout, ledger, holds, freeze, pipeline §10.2
  keywords.py        the keyword table as data (49 FeatureSpecs + built-in facts + enums)
  features.py        feature / built-in fact computation over the night's history
  evaluator.py       strict condition evaluation (all / any / not, typed comparisons)
  rulecompiler.py    English rule text → {when, decision, reason, freeze, stop}
  llm.py             optional LLM fallback with provider chain and cool-downs
  phrase_dictionary.py  test data: accepted wordings per keyword (not used at runtime)
tests/
  test_*.py          pytest suites          fixtures/   Night JSON files and phrase cases
  replay.py          grades a Night JSON against a URL
  loadtest.py        parallel-night load test
  edge_cases.py      88 spec-cited edge cases
  blackbox/          stand-alone black-box demo and stress harness
docs/
  IMPLEMENTATION_PLAN.md, OFFICIAL_REQUIREMENTS.md, SYSTEM_ARCHITECTURE.md, PROJECT_OVERVIEW.md
  reports/           generated test reports
scripts/             run_local.ps1, graphify setup
```

## Judgement calls (spec is silent)
- Several matching rules: the most severe decision wins (DECLINE > HOLD > APPROVE); reason codes
  follow evaluation order, deduplicated, with `NONE` dropped when another reason exists.
- Duplicate detection compares the event without `received_at`.

See `AGENTS.md` for a code map aimed at LLMs and agents.
