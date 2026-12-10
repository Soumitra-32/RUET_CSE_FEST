# AGENTS.md: guide for LLMs and agents working on Night Watch

Night Watch is a real-time bank fraud rule engine (RUET CSE Fest 2K27 hackathon).
Spec: `docs/IMPLEMENTATION_PLAN.md` (summary and design decisions). The original PDFs are the source of truth.

## Map
- `app/server.py`: ASGI entry (`app.server:app`), `/health`, `/decide`
- `app/validation.py`: 400 error codes
- `app/session.py`: per-night state, seq ordering, duplicates, gap timeout, ledger, pipeline steps 1–7
- `app/keywords.py`: the keyword table as data (features are `FeatureSpec`s)
- `app/features.py`: computes features and built-in facts from history
- `app/evaluator.py`: strict condition evaluation
- `app/rulecompiler.py`: English rule text → `{when, decision, reason, freeze, stop}`
- `app/llm.py`: optional LLM fallback, provider chain (see `.env.example`)
- `app/phrase_dictionary.py`: test-only data of accepted wordings
- `tests/`: pytest suites, `replay.py` (grades a Night JSON against a URL), `loadtest.py`, `edge_cases.py`, `blackbox/`
- `docs/`: plan, requirements, architecture; `docs/reports/`: generated reports

## Invariants (do not break)
1. Exactly one uvicorn worker. State is in memory.
2. Per session, events are processed strictly in seq order by one drain task.
3. Duplicates return the stored response verbatim; fingerprints ignore `received_at`.
4. A 400 never changes state or takes a seq's turn.
5. Never return 422; drop an unparseable rule instead.
6. Never add fraud heuristics. Only the live ruleset decides.

## Commands
```bash
python -m pytest -q tests/
uvicorn app.server:app --port 8000
python tests/replay.py http://127.0.0.1:8000
python tests/loadtest.py http://127.0.0.1:8000
```
