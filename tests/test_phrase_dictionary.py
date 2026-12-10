"""Semantic tests for the phrase dictionary (app/phrase_dictionary.py).

Every dictionary entry becomes one case: the wording goes straight into the deterministic
compiler and the compiled JSON must equal the exact expected JSON (type-strict). Near-miss
cases also assert the forbidden reading is not produced; ambiguous cases must be rejected,
flagged not-confident, or read as undefined.

Cases that fail on the current compiler are recorded in tests/fixtures/phrase_cases.json
(baseline_parser_ok = false) and run as strict xfail: they stay visible, and the moment the
compiler is fixed they XPASS and fail the run until the baseline is regenerated with
`python tests/phrase_report.py`.
"""
import json
import os

import pytest

from app.keywords import BUILTIN_FACTS, FEATURES
from app.phrase_dictionary import KEYWORD_PHRASES, generate_cases
try:
    from tests.phrase_eval import evaluate
except ImportError:  # run from inside tests/
    from phrase_eval import evaluate

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "phrase_cases.json")
CASES = generate_cases()
with open(FIXTURE, encoding="utf-8") as f:
    BASELINE = {c["id"]: c for c in json.load(f)}


def _params():
    for c in CASES:
        b = BASELINE.get(c.id)
        marks = []
        if b is not None and not b["baseline_parser_ok"]:
            marks.append(pytest.mark.xfail(strict=True, reason="known compiler gap: " + ", ".join(b["baseline_failures"])))
        yield pytest.param(c, id=c.id, marks=marks)


@pytest.mark.parametrize("case", list(_params()))
def test_phrase(case):
    r = evaluate(case)
    assert r["ok"], (f"{case.id}: {', '.join(r['failures'])}\n  wording:  {case.text}\n"
                     f"  expected: {json.dumps(case.when, ensure_ascii=False)} {case.outcome}\n"
                     f"  got:      {json.dumps(r['got'], ensure_ascii=False)} {r['got_outcome']} "
                     f"confident={r['confident']} error={r['error']}")


def test_fixture_matches_dictionary():
    """The recorded baseline must describe exactly the current dictionary (regenerate after edits)."""
    assert set(BASELINE) == {c.id for c in CASES}, "run: python tests/phrase_report.py"
    for c in CASES:
        b = BASELINE[c.id]
        assert b["text"] == c.text and b["expected_when"] == c.when, f"{c.id} changed: run python tests/phrase_report.py"


def test_every_keyword_has_wordings():
    missing = [k for k in list(FEATURES) + list(BUILTIN_FACTS) if not KEYWORD_PHRASES.get(k)]
    assert not missing, f"keywords without dictionary wordings: {missing}"


def test_comparators_never_merged():
    from app.phrase_dictionary import COMPARISON_PHRASES
    for shape, rows in COMPARISON_PHRASES.items():
        ops = {op for _, op in rows}
        assert ops == {"gte", "gt", "lte", "lt"}, shape
