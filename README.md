# Night Watch: Byte City Bank real-time rule engine

RUET CSE Fest 2K27 · BYTE CITY AI Hackathon · Mission 01.

A single HTTPS service (`GET /health`, `POST /decide`) that orders each night's messy event stream,
keeps an exact ledger, turns the risk desk's spoken English rules into exact rules on the fly, and
returns the one correct decision for every event.

* Pure Python 3.10+, only dependency: `uvicorn` (raw ASGI, in-memory state, one worker)
* Deterministic English → rule compiler with semantic matching against the keyword table
* Night 0 replay: 46/46 checks · 116 tests · p99 under 50 ms under 20 parallel nights

```bash
pip install -r requirements.txt
uvicorn app.server:app --host 0.0.0.0 --port 8000 --workers 1
```

See `IMPLEMENTATION_PLAN.md` for the design, and `AGENTS.md` for a map of the code.
