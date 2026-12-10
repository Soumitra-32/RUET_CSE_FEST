"""Condition evaluation (Rule Language §1.3, §1.4). Strict: never raises."""
from __future__ import annotations

import unicodedata

from .features import MISSING, same


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def eval_leaf(op: str, fv, value) -> bool:
    if op == "is_missing":
        return fv is MISSING
    if fv is MISSING:
        return False
    try:
        if op == "eq":
            return same(fv, value)
        if op == "neq":
            # different JSON type -> leaf false (type mismatch)
            if isinstance(fv, bool) != isinstance(value, bool):
                return False
            if _is_int(fv) != _is_int(value) or isinstance(fv, str) != isinstance(value, str):
                return False
            return not same(fv, value)
        if op in ("gt", "gte", "lt", "lte"):
            if not _is_int(fv) or not _is_int(value):
                return False
            if op == "gt":
                return fv > value
            if op == "gte":
                return fv >= value
            if op == "lt":
                return fv < value
            return fv <= value
        if op == "in":
            if not isinstance(value, list):
                return False
            return any(same(fv, x) for x in value)
        if op == "not_in":
            if not isinstance(value, list):
                return False
            if isinstance(fv, (dict, list)):
                return False
            return not any(same(fv, x) for x in value)
        if op == "contains_any":
            if not isinstance(fv, str) or not isinstance(value, list):
                return False
            hay = _norm(fv)
            for x in value:
                if isinstance(x, str) and _norm(x) in hay:
                    return True
            return False
    except Exception:
        return False
    return False


def eval_cond(cond, get_fact) -> bool:
    """get_fact(name) -> value or MISSING (memoised by caller)."""
    if "all" in cond:
        return all(eval_cond(c, get_fact) for c in cond["all"])
    if "any" in cond:
        return any(eval_cond(c, get_fact) for c in cond["any"])
    if "not" in cond:
        return not eval_cond(cond["not"], get_fact)
    return eval_leaf(cond.get("op"), get_fact(cond.get("fact")), cond.get("value"))


def facts_read(cond, out: list):
    if "all" in cond:
        for c in cond["all"]:
            facts_read(c, out)
    elif "any" in cond:
        for c in cond["any"]:
            facts_read(c, out)
    elif "not" in cond:
        facts_read(cond["not"], out)
    else:
        f = cond.get("fact")
        if f and f not in out:
            out.append(f)
    return out
