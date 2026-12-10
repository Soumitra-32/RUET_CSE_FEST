# Night Watch — Real-Time Fraud Rule Engine

RUET CSE Fest 2K27 · BYTE CITY AI Hackathon · Mission 01 (Online Preliminary)

Night Watch is one HTTPS service for Byte City Bank. It puts each night's out-of-order event stream back in order, keeps an exact ledger, compiles the risk desk's English rules into exact logic, and returns one correct, explained decision per event.

| | |
|---|---|
| **Base URL** | https://night-watch-ivp6.onrender.com |
| **Repository** | https://github.com/Soumitra-32/RUET_CSE_FEST |
| **Team** | Ju_DynastyX |
| **Explanation video** | https://www.youtube.com/watch?v=cvDXlAUPJxM |

## AI tools used

**At runtime (LLM inside the service):**

| Role | Provider | Model |
|---|---|---|
| Primary | Cerebras (`https://api.cerebras.ai/v1`) | `gpt-oss-120b` |
| Fallback | Groq (`https://api.groq.com/openai/v1`), two keys | `openai/gpt-oss-120b` |

- The LLM translates a rule's English text into rule JSON **only when the deterministic parser is not confident**.
- Providers are tried in order; one that times out, errors or hits a rate limit rests briefly and the next is used.
- All calls share one time budget (`LLM_TIMEOUT_S=3`), so every `/decide` stays well under the 8 s limit.
- LLM output is checked against the official keyword table before use. If every provider fails, the parser's result is used, so the service never depends on an LLM to answer.

**During development:**

| Tool | Used for |
|---|---|
| Claude (Anthropic) | AI coding assistant: design, implementation, testing and documentation. Not called by the running service. |

## Architecture

```mermaid
flowchart TB
    G["Grader"] -->|"POST /decide"| V["Validation<br/>400 errors, no state change"]
    V --> S["Per-night Session<br/>seq order · 1500 ms gap · duplicates / 409"]
    S --> P["Decision pipeline<br/>frozen → funds → rules → hold capacity → freeze → apply"]
    P --> E["Rule engine<br/>compiled rules · facts / features"]
    E --> P
    P -->|"JSON decision"| G

    R["English rule text<br/>(SESSION_START / RULES_UPDATE)"] --> C["Deterministic compiler"]
    C -->|"confident"| J["Cached rule JSON<br/>when · then · stop"]
    C -->|"low confidence"| L["LLM chain<br/>Cerebras → Groq (gpt-oss-120b)"]
    L --> K{"Keyword-table check"}
    K -->|"valid"| J
    K -->|"invalid / failure"| F["Parser result kept"] --> J
    J --> E
```

- **One worker, state in memory.** Each `session_id` has its own `Session`; one drain task per night processes events strictly in seq order, so balances never race.
- **Ordering and idempotency.** A missing seq is awaited at most `gap_timeout_ms` (1500 ms), then given up; a late copy gets `409 STALE_SEQ`. A duplicate gets its stored response verbatim; the same seq with a different payload gets `409 PAYLOAD_MISMATCH`. A `400` never changes state.
- **Rules.** The compiler maps each phrase onto the official keyword table and builds `all / any / not` conditions. Rules run by priority (ties by id) and honour the stop flag. A phrase that matches no keyword reads as a missing fact.
- **Facts.** All 49 features are declared as data and computed over the night's history with the spec's windows, floored minutes, strict types and `null` for missing values. Responses echo every fact the enabled rules read.
- **Pipeline (§10.2).** Money in → frozen → insufficient funds → rules → hold capacity per Dhaka hour → freeze → apply. Analyst verdicts release or capture holds. Only the live rules decide; there are no home-made fraud checks.

## Tech stack

| Layer | Tool |
|---|---|
| Runtime / API | Python 3.10+, raw ASGI on `uvicorn` (single worker) |
| Concurrency | `asyncio`, one drain task per night |
| Rule compiler | Deterministic parser + keyword table as data |
| LLM (runtime) | Cerebras `gpt-oss-120b` → Groq `openai/gpt-oss-120b`, OpenAI-compatible API via stdlib `urllib` |
| AI assistant (development) | Claude (Anthropic) |
| Deploy | Render (Docker), `render.yaml`, `/health` check |
| Tests | `pytest`, Night 0 replay, load test |

## Project structure

```
app/
  server.py         GET /health, POST /decide
  validation.py     request checks → 400 error codes
  session.py        per-night state: ordering, duplicates, ledger, holds, freeze, pipeline
  rulecompiler.py   English rule text → rule JSON (cached)
  llm.py            LLM provider chain (Cerebras → Groq)
  evaluator.py      all / any / not evaluation
  features.py       features and built-in facts over history
  keywords.py       official keyword table as data
tests/
  test_compiler.py  test_phrasings.py  test_engine.py
  replay.py         replays a Night file against a URL and grades every field
  loadtest.py       parallel nights with request bursts
  fixtures/Night_Watch_Night_0.json
scripts/run_local.ps1   Dockerfile   render.yaml   Procfile
requirements.txt   requirements-dev.txt   .env.example
```

## Setup

Requires Python 3.10+ and pip. No database or other runtime is needed.

```bash
git clone https://github.com/Soumitra-32/RUET_CSE_FEST
cd RUET_CSE_FEST
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env        # optional: add LLM keys (Windows: copy .env.example .env)
uvicorn app.server:app --host 0.0.0.0 --port 8000 --workers 1
```

Always use **one** worker. The service also runs with no API keys, using the parser alone.

```bash
curl http://localhost:8000/health
# {"status": "ok"}
```

## Tests

```bash
python -m pytest -q tests/                                    # 120 passed
python tests/replay.py http://localhost:8000                  # Night 0: 46/46 checks passed
python tests/loadtest.py http://localhost:8000                # 20 parallel nights: 0 errors
python tests/replay.py https://night-watch-ivp6.onrender.com  # deployed service
```

`replay.py` sends out-of-order waves concurrently, like the grader, and checks status, decision, reason codes, matched rules, actions, balance and every fact.

## Deployment

1. Render → **New → Blueprint** → this repository (`render.yaml`: Docker, health check `/health`).
2. Add the LLM variables below as secrets in the Render dashboard. Never commit keys.
3. Keep `/health` pinged every 5 minutes (e.g. UptimeRobot) for the 48-hour evaluation window.
4. `autoDeploy` is off: a restart wipes in-memory nights, so do not redeploy during evaluation.

## Environment variables

| Name | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL` | unset | Provider 1 (Cerebras, `gpt-oss-120b`) |
| `OPENAI_API_KEY_n`, `OPENAI_BASE_URL_n`, `OPENAI_MODEL_n` | unset | Fallback providers, n = 2…5 (Groq) |
| `LLM_TIMEOUT_S` | `5.5` (we use `3`) | Total LLM time per rule |
| `LOG_LEVEL` | `WARNING` | Logging level |
| `PORT` | `8000` | Port inside Docker |

See `.env.example` for a template.

## Design decisions and limitations

- **Several matching rules:** the spec does not say how to combine them; the most severe decision wins (DECLINE > HOLD > APPROVE), with reason codes and matched rules in evaluation order.
- **In-memory state:** a restart loses open nights; mitigated by one worker, no redeploys and an uptime pinger.
- **Unseen wordings:** a phrase that maps to no keyword reads as missing unless the LLM resolves it.
