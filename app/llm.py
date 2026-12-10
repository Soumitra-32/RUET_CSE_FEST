"""Optional LLM fallback for rule texts the deterministic parser is unsure about.

Enabled only when ANTHROPIC_API_KEY (or OPENAI_API_KEY) is set. Uses stdlib urllib
in a worker thread, so there are no extra dependencies. Output is validated against
the keyword table before it is trusted.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import urllib.request

from .keywords import BUILTIN_FACTS, DECISIONS, FEATURES, OPERATORS, REASONS, is_known_fact

TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "5.5"))


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY"))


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


def _post(url, headers, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read())


def _call(text: str) -> str:
    if os.environ.get("ANTHROPIC_API_KEY"):
        model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
        res = _post("https://api.anthropic.com/v1/messages",
                    {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
                    {"model": model, "max_tokens": 1500, "temperature": 0, "system": SYSTEM,
                     "messages": [{"role": "user", "content": text}]})
        return "".join(b.get("text", "") for b in res.get("content", []))
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    res = _post(base.rstrip("/") + "/chat/completions",
                {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "content-type": "application/json"},
                {"model": model, "temperature": 0,
                 "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]})
    return res["choices"][0]["message"]["content"]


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
