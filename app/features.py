"""Feature + built-in fact computation (Rule Language §1.5, §1.6)."""
from __future__ import annotations

from datetime import date

from .keywords import FEATURES, KEY_PATHS, OUT_TYPES, FeatureSpec


class _Missing:
    __slots__ = ()

    def __repr__(self):
        return "MISSING"

    def __bool__(self):
        return False


MISSING = _Missing()


def get_path(obj, path):
    """Dotted-path lookup. Absent or null -> MISSING. "" is present."""
    cur = obj
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return MISSING
        cur = cur[p]
        if cur is None:
            return MISSING
    return cur


def same(a, b) -> bool:
    """Strict JSON equality: values of different JSON types never match (bool != int)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if type(a) is not type(b):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a == b
        return False
    return a == b


def type_key(v):
    """Hashable identity respecting JSON type (for 'different values' counts)."""
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, (int, float)):
        return ("n", v)
    if isinstance(v, str):
        return ("s", v)
    return ("o", repr(v))


def _filter_ok(ev, filt) -> bool:
    if filt is None:
        return True
    path, op, val = filt
    v = get_path(ev, path)
    if op == "is_missing":
        return v is MISSING
    if v is MISSING:
        return False
    if op == "eq":
        return same(v, val)
    if isinstance(v, bool) or not isinstance(v, int):
        return False
    if op == "gte":
        return v >= val
    if op == "lte":
        return v <= val
    return False


def compute_feature(spec: FeatureSpec, ev: dict, t: int, history: list):
    """history: list of HistEntry (processed, valid, non-duplicate events, seq order),
    NOT including the current event."""
    key_path = KEY_PATHS[spec.key]
    kv = get_path(ev, key_path)
    if kv is MISSING:
        return MISSING
    lo = t - spec.window * 60 if spec.window is not None else None
    types = spec.types

    def qualifies(e, ets):
        if e["type"] not in types:
            return False
        if lo is not None and not (lo <= ets <= t):
            return False
        ek = get_path(e, key_path)
        if ek is MISSING or not same(ek, kv):
            return False
        return _filter_ok(e, spec.filt)

    agg = spec.agg
    if agg in ("last", "mins_since"):
        for h in reversed(history):
            if qualifies(h.ev, h.ts):
                if agg == "mins_since":
                    return max(0, (t - h.ts)) // 60
                v = get_path(h.ev, spec.attr)
                return v  # MISSING if latest has no value
        return MISSING

    items = [h.ev for h in history if qualifies(h.ev, h.ts)]
    if spec.include_current and qualifies(ev, t):
        items.append(ev)

    if agg == "count":
        return len(items)
    if agg == "distinct":
        s = set()
        for e in items:
            v = get_path(e, spec.attr)
            if v is not MISSING:
                s.add(type_key(v))
        return len(s)
    if agg == "sum":
        total = 0
        for e in items:
            v = get_path(e, spec.attr)
            if v is MISSING or isinstance(v, bool) or not isinstance(v, int):
                continue
            total += v
        return total
    if agg == "max":
        best = MISSING
        for e in items:
            v = get_path(e, spec.attr)
            if v is MISSING or isinstance(v, bool) or not isinstance(v, int):
                continue
            if best is MISSING or v > best:
                best = v
        return best
    return MISSING


def _date(s: str):
    try:
        return date(int(s[0:4]), int(s[5:7]), int(s[8:10]))
    except Exception:
        return None


def compute_builtin(name: str, ev: dict, t: int, ctx) -> object:
    """ctx: the Session (for balances, confirmed fraud payees, history)."""
    etype = ev.get("type")
    is_out = etype in OUT_TYPES
    is_tr = etype == "TRANSFER"
    if name == "account.balance":
        if not is_out:
            return MISSING
        return ctx.available(ev.get("account_id"))
    if name == "txn.hour":
        if not is_out:
            return MISSING
        return int(ev["ts"][11:13])
    if name == "txn.geo_is_home":
        if not is_out:
            return MISSING
        g = get_path(ev, ("geo",))
        h = get_path(ev, ("customer", "home_geo"))
        if g is MISSING or h is MISSING:
            return MISSING
        return g == h
    if name == "txn.amount_pct_of_monthly_avg":
        if not is_out:
            return MISSING
        amt = ev.get("amount")
        avg = get_path(ev, ("customer", "avg_monthly_out"))
        if not isinstance(amt, int) or not isinstance(avg, int):
            return MISSING
        return (amt * 100) // max(1, avg)
    if not is_tr:
        return MISSING
    cp = ev.get("counterparty") or {}
    if name == "counterparty.is_new":
        return cp.get("first_seen") is None
    if name == "counterparty.first_seen_days":
        fs = cp.get("first_seen")
        if fs is None:
            return MISSING
        d0 = _date(fs)
        d1 = _date(ev["ts"])
        if d0 is None or d1 is None:
            return MISSING
        return (d1 - d0).days
    if name == "counterparty.confirmed_fraud":
        return cp.get("account_id") in ctx.fraud_payees
    if name == "counterparty.mins_since_beneficiary_add":
        payee = cp.get("account_id")
        cust = get_path(ev, ("customer", "id"))
        if payee is None or cust is MISSING:
            return MISSING
        for h in reversed(ctx.history):
            e = h.ev
            if e["type"] != "BENEFICIARY_ADD":
                continue
            if not same(get_path(e, ("customer", "id")), cust):
                continue
            if same(get_path(e, ("beneficiary", "account_id")), payee):
                return max(0, t - h.ts) // 60
        return MISSING
    return MISSING


def compute_fact(name: str, ev: dict, t: int, ctx):
    if name.startswith("event."):
        return get_path(ev, tuple(name[6:].split(".")))
    spec = FEATURES.get(name)
    if spec is not None:
        return compute_feature(spec, ev, t, ctx.history)
    return compute_builtin(name, ev, t, ctx)
