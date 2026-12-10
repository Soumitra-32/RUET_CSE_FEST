"""Measure rule-compiler accuracy against the phrase dictionary and write the reports.

usage:
  python tests/phrase_report.py                      # parser only
  python tests/phrase_report.py --llm [--model M]    # also the production path with the LLM fallback
                                                     # (reads OPENAI_* / ANTHROPIC_* from the environment or .env)
Writes:
  tests/fixtures/phrase_cases.json   every case: text, exact expected JSON, parser-only baseline result
  PHRASE_DICTIONARY_COVERAGE.md      keyword and expression coverage
  FALSE_POSITIVE_ANALYSIS.md         near-miss pairs and ambiguity handling
  COMPILER_ACCURACY_REPORT.md        accuracy, failure breakdown, parser vs parser+LLM
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_env(model):
    path = os.path.join(ROOT, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
    if model:
        os.environ["OPENAI_MODEL"] = model


ap = argparse.ArgumentParser()
ap.add_argument("--llm", action="store_true")
ap.add_argument("--model", default=None)
ap.add_argument("--conc", type=int, default=8, help="parallel LLM compiles")
ap.add_argument("--delay", type=float, default=0.0, help="seconds to wait after each compile (rate limits)")
ARGS = ap.parse_args() if __name__ == "__main__" else ap.parse_args([])
if ARGS.llm:
    _load_env(ARGS.model or os.environ.get("OPENAI_MODEL") or "gpt-oss-120b")
else:
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        os.environ.pop(k, None)

sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from app import rulecompiler  # noqa: E402
from app.keywords import BUILTIN_FACTS, EVENT_FIELDS, FEATURES  # noqa: E402
from app.phrase_dictionary import (KEYWORD_PHRASES, NEAR_MISS_PAIRS, UNDEF, generate_cases)  # noqa: E402
from phrase_eval import FAILURE_TYPES, evaluate  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "phrase_cases.json")


async def _compile_prod(texts, conc=8):
    sem = asyncio.Semaphore(conc)
    out = {}

    async def one(t):
        async with sem:
            try:
                out[t] = await rulecompiler.compile_text(t)
            except Exception as e:
                out[t] = e
            r = out[t]
            tried_llm = isinstance(r, Exception) or r[6] == "llm" or not r[5]
            if ARGS.delay and tried_llm:
                await asyncio.sleep(ARGS.delay)
    await asyncio.gather(*(one(t) for t in texts))
    return out


def run_parser(cases):
    return [evaluate(c) for c in cases]


def run_llm(cases):
    rulecompiler._CACHE.clear()
    prod = asyncio.run(_compile_prod([c.text for c in cases], ARGS.conc))
    res = []
    for c in cases:
        r = prod[c.text]
        compiled = r if isinstance(r, Exception) else r[:6]
        e = evaluate(c, compiled)
        e["source"] = None if isinstance(r, Exception) else r[6]
        res.append(e)
    return res


def pct(a, b):
    return f"{(100.0 * a / b):.1f}%" if b else "n/a"


def j(x, n=160):
    s = json.dumps(x, ensure_ascii=False)
    s = s.replace("|", "\\|")
    return s if len(s) <= n else s[: n - 1] + "…"


def summary(rs):
    exact = [r for r in rs if r["expect"] == "exact"]
    amb = [r for r in rs if r["expect"] != "exact"]
    return {
        "total": len(rs), "ok": sum(r["ok"] for r in rs),
        "correct": sum(r["ok"] for r in exact), "incorrect": sum(1 for r in exact if not r["ok"] and not r["rejected"]),
        "rejected_valid": sum(1 for r in exact if r["rejected"]),
        "confident_wrong": sum(1 for r in rs if "incorrectly marked confident" in r["failures"]),
        "false_pos": sum(1 for r in rs if "produced the forbidden near-miss reading" in r["failures"]
                         or "incorrectly accepted ambiguous phrase" in r["failures"]),
        "false_neg": sum(1 for r in exact if not r["ok"] and (r["rejected"] or _undef(r["got"]))),
        "uncertain_correct": sum(1 for r in exact if r["ok"] and r["confident"] is False),
        "amb_total": len(amb), "amb_ok": sum(r["ok"] for r in amb),
    }


def _undef(c):
    return json.dumps(c).find(UNDEF) >= 0 if c is not None else False


def by(rs, key):
    d = collections.OrderedDict()
    for r in rs:
        d.setdefault(r[key] or "(structure)", []).append(r)
    return d


def write_fixture(cases, base):
    data = []
    for c, r in zip(cases, base):
        data.append({"id": c.id, "keyword": c.keyword, "category": c.category, "text": c.text,
                     "expected_when": c.when, "expected_outcome": list(c.outcome) if c.outcome else None,
                     "expect": c.expect, "must_not": c.must_not, "pair": c.pair, "note": c.note,
                     "baseline_parser_ok": r["ok"], "baseline_failures": r["failures"]})
    with open(FIXTURE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def coverage_md(cases, base):
    all_kw = list(FEATURES) + list(BUILTIN_FACTS)
    covered = set(KEYWORD_PHRASES)
    rs_by_kw = by([r for r in base if r["id"].startswith("KW-")], "keyword")
    L = ["# Phrase dictionary coverage\n",
         "Source: [app/phrase_dictionary.py](app/phrase_dictionary.py). Generated by `python tests/phrase_report.py`.\n",
         f"- Keywords in the table: **{len(FEATURES)} features + {len(BUILTIN_FACTS)} built-in facts**; "
         f"event fields: {len(EVENT_FIELDS)}.",
         f"- Features covered: **{sum(1 for k in FEATURES if k in covered)}/{len(FEATURES)}**; built-ins covered: "
         f"**{sum(1 for k in BUILTIN_FACTS if k in covered)}/{len(BUILTIN_FACTS)}**; event fields covered: "
         f"{sum(1 for k in EVENT_FIELDS if k in covered)}/{len(EVENT_FIELDS)} (the common ones).",
         f"- Wordings: {sum(len(v) for v in KEYWORD_PHRASES.values())} keyword wordings, rendered with the comparator "
         f"and outcome templates into **{len(cases)} test cases** in total.\n",
         "Each keyword wording is rendered with several comparators (`X or more`, `at least X`, `more than X`, "
         "`X or less`, `no more than X`, `less than X`) and several outcome/word-order frames, so one wording yields "
         "up to 3 cases. Wordings that only fit a fixed value (enums, booleans, quoted text) yield 1 case.\n",
         "## Keywords\n",
         "| Keyword | Wordings | Cases | Operators tested | Categories | Parser accuracy |",
         "|---|---:|---:|---|---|---:|"]
    for kw in list(FEATURES) + list(BUILTIN_FACTS) + [k for k in KEYWORD_PHRASES if k.startswith("event.")]:
        ps = KEYWORD_PHRASES.get(kw, [])
        rs = rs_by_kw.get(kw, [])
        ops = sorted({(r["expected"] or {}).get("op") for r in rs if isinstance(r["expected"], dict)} - {None})
        cats = sorted({p.category for p in ps})
        acc = f"{sum(r['ok'] for r in rs)}/{len(rs)}" if rs else "—"
        L.append(f"| `{kw}` | {len(ps)} | {len(rs)} | {', '.join(ops) or '—'} | {', '.join(cats) or '—'} | {acc} |")
    missing = [k for k in all_kw if k not in covered]
    L.append("")
    L.append("Not covered: " + (", ".join(f"`{m}`" for m in missing) if missing else "none (every feature and built-in fact has wordings)."))
    rare = [f for f in EVENT_FIELDS if f not in covered]
    L.append(f"\nEvent fields without dedicated wordings (rare in rules; read by exact dotted name): "
             + ", ".join(f"`{f}`" for f in rare) + ".\n")
    L.append("## Expression categories\n")
    L.append("| Category | Cases | Parser correct |\n|---|---:|---:|")
    for cat, rs in by(base, "category").items():
        L.append(f"| {cat} | {len(rs)} | {sum(r['ok'] for r in rs)} ({pct(sum(r['ok'] for r in rs), len(rs))}) |")
    L.append("\nCategory meanings: **canonical** = desk wording from the Rule Language examples; **synonym** = "
             "different words, same keyword; **informal**/**banking** = everyday or banking-staff wording with an exact "
             "meaning; **word_order** = condition before/after the outcome; **temporal** = window wording; "
             "**logic**/**negation** = grouping and `not`; **bangla**/**types** = values; **near_miss** = pairs that "
             "must compile differently; **ambiguous** = must be rejected or flagged, never guessed; **action** = outcome wording.\n")
    return "\n".join(L)


def false_positive_md(base):
    idx = {r["id"]: r for r in base}
    L = ["# False-positive and near-miss analysis\n",
         "Pairs of wordings that look alike but must compile to different meanings. For each side: the exact "
         "expected JSON, what the parser produced, and the wrong reading it must never produce. Parser-only "
         "results (no LLM). Generated by `python tests/phrase_report.py`.\n"]
    ok_pairs = sum(1 for i in range(len(NEAR_MISS_PAIRS)) if idx[f"NM-{i}a"]["ok"] and idx[f"NM-{i}b"]["ok"])
    L.append(f"**{ok_pairs}/{len(NEAR_MISS_PAIRS)} pairs fully correct.**\n")
    L.append("| # | Distinction | Side | Wording (condition) | Expected | Parser got | Confident | Result |")
    L.append("|---|---|:---:|---|---|---|:---:|:---:|")
    for i, p in enumerate(NEAR_MISS_PAIRS):
        for side in ("a", "b"):
            r = idx[f"NM-{i}{side}"]
            cond = r["text"].replace("If ", "", 1).split(", hold it for the analysts")[0]
            L.append(f"| {i + 1} | {p.distinction if side == 'a' else ''} | {side.upper()} | {j(cond, 140)} | `{j(r['expected'], 120)}` | "
                     f"`{j(r['got'], 120)}` | {'yes' if r['confident'] else 'no'} | {'✅' if r['ok'] else '❌ ' + ', '.join(r['failures'])} |")
    L.append("\n## Ambiguous and out-of-convention wording\n")
    L.append("These must be rejected, flagged not-confident (so the LLM fallback, if enabled, reviews them), or compile "
             "to the undefined fact (reads as missing, never fires). A confident compile to a real keyword is a failure.\n")
    L.append("| ID | Wording | Why it is ambiguous | Parser result | Confident | Result |\n|---|---|---|---|:---:|:---:|")
    for r in base:
        if r["expect"] == "reject_or_uncertain":
            got = "rejected: " + (r["error"] or "") if r["rejected"] else j(r["got"], 100)
            L.append(f"| {r['id']} | {j(r['text'], 120)} | {r['note']} | `{got}` | "
                     f"{'—' if r['confident'] is None else ('yes' if r['confident'] else 'no')} | {'✅' if r['ok'] else '❌ ' + ', '.join(r['failures'])} |")
    L.append("\n## Design rules the dictionary enforces\n")
    L.append("- Comparators are never merged: `at least`/`X or more` = gte, `more than` = gt, `no more than`/`X or less` = lte, `less than` = lt.\n"
             "- \"before this one\" alone means the current event is **not** counted; inclusion must be said.\n"
             "- A count keyed on the wrong thing (account vs card, payees vs senders) is undefined, not the nearest feature.\n"
             "- A window the table does not define (15-minute failed logins, 24 hours, a calendar day) is undefined.\n"
             "- `beneficiary` is only a payee synonym in \"added as a beneficiary\".\n"
             "- Vague words, `unless`, `block`/`reject`, and bare `A or B and C` are never resolved by guessing.\n")
    return "\n".join(L)


def accuracy_md(base, llm, model, dur):
    sb = summary(base)
    L = ["# Compiler accuracy report\n",
         "Measured by `python tests/phrase_report.py` against every case of the phrase dictionary "
         "([app/phrase_dictionary.py](app/phrase_dictionary.py)). Every case has an exact expected compiled JSON "
         "(or an expected rejection/uncertain result); equality is strict about types (`true` ≠ `1`, `\"7000\"` ≠ `7000`).\n",
         "**Before** = the deterministic parser alone (the deployed behaviour without an API key).  ",
         (f"**After** = the production path `compile_text` with the LLM fallback on (`{model}` via the configured "
          "OpenAI-compatible endpoint): rules the parser rejects or flags as not confident are re-translated by the model "
          "and validated against the keyword table. No compiler code was changed." if llm else
          "**After**: not measured in this run (use `--llm`). No compiler code was changed."), "\n"]
    L.append("## Totals\n")
    L.append("| Metric | Before (parser) |" + (" After (parser + LLM) |" if llm else ""))
    L.append("|---|---:|" + ("---:|" if llm else ""))
    sa = summary(llm) if llm else None
    rows = [("Total phrases (cases)", "total"), ("Passed", "ok"), ("Correct compilations (exact cases)", "correct"),
            ("Incorrect compilations", "incorrect"), ("Valid phrases rejected", "rejected_valid"),
            ("**Wrong and marked confident**", "confident_wrong"), ("False positives (forbidden or ambiguous reading accepted)", "false_pos"),
            ("False negatives (valid phrase rejected or read as undefined)", "false_neg"),
            ("Correct but flagged not-confident", "uncertain_correct"), ("Ambiguous phrases handled safely", "amb_ok")]
    for label, k in rows:
        v = f"{sb[k]}" + (f" / {sb['amb_total']}" if k == "amb_ok" else "")
        line = f"| {label} | {v} |"
        if llm:
            line += f" {sa[k]}" + (f" / {sa['amb_total']}" if k == "amb_ok" else "") + " |"
        L.append(line)
    L.append(f"| Accuracy | **{pct(sb['ok'], sb['total'])}** |" + (f" **{pct(sa['ok'], sa['total'])}** |" if llm else ""))
    kws = sorted({r["keyword"] for r in base if r["id"].startswith("KW-")})
    L.append(f"\nKeywords covered: {len(kws)} (features, built-in facts and common event fields). Run time {dur:.1f} s.\n")

    def fail_table(rs, title):
        c = collections.Counter(f for r in rs for f in r["failures"])
        L.append(f"## Failure breakdown: {title}\n")
        L.append("| Failure type | Cases |\n|---|---:|")
        for t in FAILURE_TYPES:
            L.append(f"| {t} | {c.get(t, 0)} |")
        L.append("")
    fail_table(base, "before (parser)")
    if llm:
        fail_table(llm, "after (parser + LLM)")

    L.append("## Accuracy per category\n")
    L.append("| Category | Cases | Before |" + (" After |" if llm else "") + "\n|---|---:|---:|" + ("---:|" if llm else ""))
    lb = by(llm, "category") if llm else {}
    for cat, rs in by(base, "category").items():
        line = f"| {cat} | {len(rs)} | {pct(sum(r['ok'] for r in rs), len(rs))} |"
        if llm:
            ls = lb.get(cat, [])
            line += f" {pct(sum(r['ok'] for r in ls), len(ls))} |"
        L.append(line)
    L.append("\n## Accuracy per keyword (keyword wording cases)\n")
    L.append("| Keyword | Cases | Before |" + (" After |" if llm else "") + "\n|---|---:|---:|" + ("---:|" if llm else ""))
    kb = by([r for r in base if r["id"].startswith("KW-")], "keyword")
    kl = by([r for r in llm if r["id"].startswith("KW-")], "keyword") if llm else {}
    for kw, rs in kb.items():
        line = f"| `{kw}` | {len(rs)} | {sum(r['ok'] for r in rs)}/{len(rs)} |"
        if llm:
            ls = kl.get(kw, [])
            line += f" {sum(r['ok'] for r in ls)}/{len(ls)} |"
        L.append(line)

    def detail(rs, title):
        bad = [r for r in rs if not r["ok"]]
        bad.sort(key=lambda r: (0 if "incorrectly marked confident" in r["failures"] or "incorrectly accepted ambiguous phrase" in r["failures"] else 1, r["id"]))
        L.append(f"\n## Every failure: {title} ({len(bad)})\n")
        L.append("Wrong-and-confident results come first: the parser trusts them, so the LLM never reviews them and they silently drive banking decisions.\n")
        for r in bad:
            src = f" · source `{r.get('source')}`" if r.get("source") else ""
            L.append(f"### {r['id']} · {', '.join(r['failures'])}{src}\n")
            L.append(f"- Wording: {r['text']}")
            L.append(f"- Expected: `{json.dumps(r['expected'], ensure_ascii=False)}` {r['expected_outcome'] or ''}")
            got = ("rejected (" + (r["error"] or "") + ")") if r["rejected"] else f"`{json.dumps(r['got'], ensure_ascii=False)}` {r['got_outcome']}"
            L.append(f"- Got: {got}, confident={r['confident']}")
            if r["note"]:
                L.append(f"- Note: {r['note']}")
            L.append("")
    detail(base, "before (parser)")
    if llm:
        detail(llm, "after (parser + LLM)")
    return "\n".join(L)


def main():
    cases = generate_cases()
    t = time.perf_counter()
    base = run_parser(cases)
    llm = None
    model = os.environ.get("OPENAI_MODEL") if ARGS.llm else None
    if ARGS.llm:
        llm = run_llm(cases)
    dur = time.perf_counter() - t
    write_fixture(cases, base)
    for name, body in (("PHRASE_DICTIONARY_COVERAGE.md", coverage_md(cases, base)),
                       ("FALSE_POSITIVE_ANALYSIS.md", false_positive_md(base)),
                       ("COMPILER_ACCURACY_REPORT.md", accuracy_md(base, llm, model, dur))):
        with open(os.path.join(ROOT, "docs", "reports", name), "w", encoding="utf-8") as f:
            f.write(body + "\n")
    s = summary(base)
    print(f"parser: {s['ok']}/{s['total']} ok, {s['confident_wrong']} wrong+confident")
    if llm:
        s2 = summary(llm)
        print(f"parser+LLM ({model}): {s2['ok']}/{s2['total']} ok, {s2['confident_wrong']} wrong+confident, "
              f"{sum(1 for r in llm if r.get('source') == 'llm')} answered by the LLM")


if __name__ == "__main__":
    main()
