"""Optional LLM fallback for rule texts the deterministic parser is unsure about.

Enabled only when an API key is set. Uses stdlib urllib in a worker thread, so there
are no extra dependencies. Output is validated against the keyword table before it is
trusted.

Provider chain (tried in this order; the next one is used when one fails):
  ANTHROPIC_API_KEY [+ ANTHROPIC_MODEL]                       optional, first if set
  OPENAI_API_KEY    + OPENAI_BASE_URL    + OPENAI_MODEL       provider 1 (any OpenAI-compatible API)
  OPENAI_API_KEY_2  + OPENAI_BASE_URL_2  + OPENAI_MODEL_2     provider 2
  OPENAI_API_KEY_3  + OPENAI_BASE_URL_3  + OPENAI_MODEL_3     provider 3 (up to _5)
A provider is skipped on a rate limit (429), server error, auth error, timeout or network
error. After a 429 it rests for its Retry-After (default 10 s, max 60 s); after an auth
error for 60 s. The whole chain shares one LLM_TIMEOUT_S budget, so a rule compile can
never push a request past the grader's 8 s limit. If every provider fails, the parser's
own result is used.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request

from .keywords import BUILTIN_FACTS, DECISIONS, FEATURES, OPERATORS, REASONS, is_known_fact

TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "5.5"))
MAX_PROVIDERS = 5
log = logging.getLogger("nightwatch.llm")

_cooldown: dict[str, float] = {}   # provider name -> monotonic time it may be used again
_cool_lock = threading.Lock()


class LLMUnavailable(Exception):
    """Every provider in the chain failed or is resting."""


def providers() -> list[dict]:
    """The configured provider chain, read from the environment at call time."""
    out = []
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        out.append({"name": "anthropic", "kind": "anthropic", "key": os.environ["ANTHROPIC_API_KEY"].strip(),
                    "model": os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5").strip(),
                    "url": "https://api.anthropic.com/v1/messages"})
    for i in range(1, MAX_PROVIDERS + 1):
        sfx = "" if i == 1 else f"_{i}"
        key = os.environ.get("OPENAI_API_KEY" + sfx, "").strip()
        if not key:
            continue
        base = (os.environ.get("OPENAI_BASE_URL" + sfx) or "https://api.openai.com/v1").strip().rstrip("/")
        out.append({"name": f"provider{i}({base.split('//')[-1].split('/')[0]})", "kind": "openai", "key": key,
                    "model": (os.environ.get("OPENAI_MODEL" + sfx) or "gpt-4o-mini").strip(),
                    "url": base + "/chat/completions"})
    return out


def available() -> bool:
    return bool(providers())


def _feature_lines():
    lines = []
    for f in FEATURES.values():
        lines.append(f"{f.name}: {f.agg} of {'/'.join(f.types)} by same {f.key}"
                     f"{'' if f.window is None else f', window {f.window}m'}"
                     f"{', current event counts' if f.include_current else ''}"
                     f"{'' if f.filt is None else f', filter {f.filt}'}"
                     f"{'' if f.attr is None else f', value {'.'.join(f.attr)}'}")
    return "\n".join(lines)


SYSTEM = f"""You compile a bank risk desk's spoken fraud rule into JSON. Output ONLY JSON:
{{"when": <condition>, "decision": "APPROVE|HOLD|DECLINE", "reason": "<reason>", "freeze": bool, "stop": bool}}
condition = {{"fact": keyword, "op": op, "value": v}} | {{"all": [..]}} | {{"any": [..]}} | {{"not": condition}}
ops: {', '.join(OPERATORS)}. Boundaries: "X or more"/"at least X" = gte; "more than X" = gt; "X or less"/"no more than X" = lte; "less than X" = lt.
"is one of" = in, "is none of" = not_in, "contains any of these, ignoring case" = contains_any, "is missing or null" = is_missing, "is not equal to"/"something other than" = neq.
"it is not the case that ..." = not. Numbers are integers; quoted text keeps exact case. "the number 1" is an integer, "the string \\"7000\\"" is a string.
Enum values: rails NPSB BEFTN RTGS INTERNAL; segments STUDENT SALARIED BUSINESS ELDERLY EXPAT_FAMILY GENERAL; age bands 18-25 26-35 36-45 46-59 60+ ("aged 60 or more" = event.customer.age_band eq "60+"); entry modes ONLINE POS.
Reasons: {', '.join(REASONS)}. "don't check any further rules" = stop true, "keep checking the rest" = stop false. freeze only if "freeze the account".
Event fields: event.<path> e.g. event.amount, event.rail, event.memo, event.customer.segment, event.customer.age_band, event.customer.account_age_days,
event.customer.last_active_days, event.customer.avg_monthly_out, event.customer.home_geo, event.geo, event.device_id, event.merchant.category,
event.merchant.country, event.entry_mode, event.biller_category, event.counterparty.bank, event.counterparty.name, event.agent_id, event.card_id, event.type.
Built-in facts: {', '.join(BUILTIN_FACTS)}.
counterparty.is_new = "a transfer to a payee they have never paid before" (eq true).
Features (exactly one must fit: event types, key, window AND whether the current event counts all have to match):
{_feature_lines()}
If the text mentions anything not defined here (a risk score, a window not listed), use fact "x.undefined".
"""


def _post(url, headers, payload, timeout):
    headers = dict(headers, **{"User-Agent": "night-watch"})
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _call_one(p: dict, text: str, timeout: float) -> str:
    if p["kind"] == "anthropic":
        res = _post(p["url"], {"x-api-key": p["key"], "anthropic-version": "2023-06-01",
                               "content-type": "application/json"},
                    {"model": p["model"], "max_tokens": 1500, "temperature": 0, "system": SYSTEM,
                     "messages": [{"role": "user", "content": text}]}, timeout)
        return "".join(b.get("text", "") for b in res.get("content", []))
    res = _post(p["url"], {"Authorization": f"Bearer {p['key']}", "content-type": "application/json"},
                {"model": p["model"], "temperature": 0,
                 "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]}, timeout)
    return res["choices"][0]["message"]["content"]


def _rest(name: str, seconds: float):
    with _cool_lock:
        _cooldown[name] = max(_cooldown.get(name, 0.0), time.monotonic() + seconds)


def _resting(name: str) -> bool:
    with _cool_lock:
        return _cooldown.get(name, 0.0) > time.monotonic()


def _retry_after(e: urllib.error.HTTPError) -> float:
    try:
        return min(60.0, max(1.0, float(e.headers.get("Retry-After", "10"))))
    except (TypeError, ValueError):
        return 10.0


def _call(text: str) -> str:
    """Try each provider in order until one answers, within one shared TIMEOUT_S budget."""
    deadline = time.monotonic() + TIMEOUT_S
    errors = []
    for p in providers():
        if _resting(p["name"]):
            errors.append(f"{p['name']}: resting")
            continue
        left = deadline - time.monotonic()
        if left < 0.3:
            errors.append("time budget used up")
            break
        try:
            out = _call_one(p, text, left)
            log.info("llm answered by %s (%s)", p["name"], p["model"])
            return out
        except urllib.error.HTTPError as e:
            if e.code == 429:
                _rest(p["name"], _retry_after(e))
            elif e.code in (401, 403):
                _rest(p["name"], 60.0)
            errors.append(f"{p['name']}: HTTP {e.code}")
        except Exception as e:  # timeout, connection error, bad response shape
            errors.append(f"{p['name']}: {type(e).__name__}")
        log.warning("llm provider failed, trying next: %s", errors[-1])
    raise LLMUnavailable("; ".join(errors) or "no provider configured")


def _valid_cond(c, depth=0) -> bool:
    if depth > 8 or not isinstance(c, dict):
        return False
    if "all" in c:
        return isinstance(c["all"], list) and all(_valid_cond(x, depth + 1) for x in c["all"])
    if "any" in c:
        return isinstance(c["any"], list) and all(_valid_cond(x, depth + 1) for x in c["any"])
    if "not" in c:
        return _valid_cond(c["not"], depth + 1)
    if c.get("op") not in OPERATORS or not isinstance(c.get("fact"), str):
        return False
    if not is_known_fact(c["fact"]):
        c["fact"] = "x.undefined"
    return True


async def translate(text: str):
    raw = await asyncio.wait_for(asyncio.to_thread(_call, text), timeout=TIMEOUT_S + 0.5)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    obj = json.loads(m.group(0))
    when = obj.get("when")
    if not _valid_cond(when):
        return None
    d, r = obj.get("decision"), obj.get("reason")
    if d not in DECISIONS or r not in REASONS:
        return None
    return when, d, r, bool(obj.get("freeze")) and d == "DECLINE", bool(obj.get("stop"))
