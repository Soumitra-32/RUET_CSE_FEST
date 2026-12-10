"""Shared evaluation for the phrase dictionary: run one case through the compiler and
classify the result. Used by tests/test_phrase_dictionary.py and tests/phrase_report.py."""
from __future__ import annotations

import json

from app.keywords import FEATURES
from app.phrase_dictionary import UNDEF, GenCase
from app.rulecompiler import parse_rule_text

FAILURE_TYPES = [
    "incorrectly marked confident",
    "wrong keyword",
    "wrong operator",
    "wrong numerical value",
    "wrong data type",
    "wrong grouping",
    "wrong negation scope",
    "wrong temporal interpretation",
    "wrong outcome",
    "produced the forbidden near-miss reading",
    "incorrectly accepted ambiguous phrase",
    "incorrectly rejected valid phrase",
]


def canon(x) -> str:
    """Strict, type-preserving equality key (True != 1, "7000" != 7000)."""
    return json.dumps(x, sort_keys=True, ensure_ascii=False)


def _contains_undef(c) -> bool:
    if isinstance(c, dict):
        if c.get("fact") == UNDEF:
            return True
        return any(_contains_undef(v) for v in c.values() if isinstance(v, (dict, list)))
    if isinstance(c, list):
        return any(_contains_undef(v) for v in c)
    return False


def _temporal_sibling(a: str, b: str) -> bool:
    sa, sb = FEATURES.get(a), FEATURES.get(b)
    if not sa or not sb:
        return False
    return (sa.agg, sa.types, sa.key, sa.filt, sa.attr) == (sb.agg, sb.types, sb.key, sb.filt, sb.attr) and \
        (sa.window, sa.include_current) != (sb.window, sb.include_current)


def diff(exp, got, out: set):
    """Collect failure types explaining exp != got."""
    if canon(exp) == canon(got):
        return
    el = isinstance(exp, dict) and "fact" in exp
    gl = isinstance(got, dict) and "fact" in got
    if el and gl:
        if exp["fact"] != got["fact"]:
            out.add("wrong temporal interpretation" if _temporal_sibling(exp["fact"], got["fact"]) else "wrong keyword")
        if exp["op"] != got["op"]:
            out.add("wrong operator")
        if canon(exp.get("value")) != canon(got.get("value")):
            ev, gv = exp.get("value"), got.get("value")
            if type(ev) is not type(gv):
                out.add("wrong data type")
            else:
                out.add("wrong numerical value")
        return
    ek = next(iter(exp)) if isinstance(exp, dict) and exp else None
    gk = next(iter(got)) if isinstance(got, dict) and got else None
    if (ek == "not") != (gk == "not"):
        out.add("wrong negation scope")
        inner_e = exp["not"] if ek == "not" else exp
        inner_g = got["not"] if gk == "not" else got
        if canon(inner_e) != canon(inner_g):
            diff(inner_e, inner_g, out)
        return
    if ek != gk or el != gl:
        out.add("wrong grouping")
        return
    if ek == "not":
        diff(exp["not"], got["not"], out)
        return
    ea, ga = exp[ek], got[gk]
    if len(ea) != len(ga):
        out.add("wrong grouping")
        return
    for a, b in zip(ea, ga):
        diff(a, b, out)


def evaluate(case: GenCase, compiled=None):
    """compiled: optional precomputed (when, decision, reason, freeze, stop, confident) or an Exception."""
    if compiled is None:
        try:
            compiled = parse_rule_text(case.text)
        except Exception as e:  # ParseError or anything else = rejection
            compiled = e
    res = {"id": case.id, "keyword": case.keyword, "category": case.category, "text": case.text,
           "expected": case.when, "expected_outcome": list(case.outcome) if case.outcome else None,
           "expect": case.expect, "pair": case.pair, "note": case.note}
    if isinstance(compiled, Exception):
        res.update(got=None, got_outcome=None, confident=None, rejected=True, error=str(compiled))
    else:
        when, d, r, fr, st, conf = compiled[:6]
        res.update(got=when, got_outcome=[d, r, fr, st], confident=bool(conf), rejected=False, error=None)
    fails: set = set()
    if case.expect == "reject_or_uncertain":
        safe = res["rejected"] or not res["confident"] or _contains_undef(res["got"])
        if not safe:
            fails.add("incorrectly accepted ambiguous phrase")
        if case.must_not is not None and not res["rejected"] and canon(res["got"]) == canon(case.must_not):
            fails.add("produced the forbidden near-miss reading")
    else:
        if res["rejected"]:
            fails.add("incorrectly rejected valid phrase")
        else:
            diff(case.when, res["got"], fails)
            if canon(res["got_outcome"]) != canon(list(case.outcome)):
                fails.add("wrong outcome")
            if case.must_not is not None and canon(res["got"]) == canon(case.must_not):
                fails.add("produced the forbidden near-miss reading")
            if fails and res["confident"]:
                fails.add("incorrectly marked confident")
    res["ok"] = not fails
    res["failures"] = sorted(fails, key=FAILURE_TYPES.index)
    return res
