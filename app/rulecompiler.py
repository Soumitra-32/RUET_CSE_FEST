"""Turns the risk desk's spoken English into exact compiled rules (Rule Language §1).

Pipeline per rule text:
  1. normalise, lift quoted literals and parentheticals into placeholders
  2. extract the outcome (decision / reason / freeze / stop)
  3. isolate the condition text
  4. parse the boolean structure (both/either/all of these/any one of these/not ...)
  5. parse every leaf: comparator + value, then map the subject onto exactly one
     keyword of the table via a semantic frame (agg, event types, key, window, ...)
A rule the parser is not confident about can be re-done by an LLM (llm.py), if an
API key is configured. Results are cached by text, so a ruleset is compiled once.
"""
from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from dataclasses import dataclass, field

from .evaluator import facts_read
from .keywords import (AGE_BANDS, BUILTIN_FACTS, FEATURES, OUT_TYPES, RAILS, SEGMENTS,
                       is_known_fact)

log = logging.getLogger("nightwatch.compiler")

UNKNOWN_FACT = "x.undefined"   # anything the keyword table does not define -> missing


# =============================================================================
# Data classes
# =============================================================================
@dataclass
class CompiledRule:
    id: str
    priority: int
    when: dict
    decision: str
    reason: str
    freeze: bool
    stop: bool
    facts: list = field(default_factory=list)
    confident: bool = True
    source: str = "parser"


@dataclass
class CompiledRuleset:
    version: str
    default_decision: str
    default_reason: str
    rules: list

    @staticmethod
    def default_only(rs):
        d = (rs or {}).get("default") or {}
        return CompiledRuleset(str((rs or {}).get("version")), d.get("decision", "APPROVE"),
                               d.get("reason", "NONE"), [])


class ParseError(Exception):
    pass


# =============================================================================
# Text normalisation
# =============================================================================
_QUOTE_RE = re.compile(r'"([^"]*)"')
_PAREN_RE = re.compile(r"\(([^()]*)\)")


@dataclass
class Ctx:
    quotes: list
    parens: list
    lists: list
    confident: bool = True


def normalise(text: str):
    text = unicodedata.normalize("NFC", text)
    text = (text.replace("’", "'").replace("‘", "'")
            .replace("“", '"').replace("”", '"').replace(" ", " "))
    quotes = []

    def q(m):
        quotes.append(m.group(1))
        return f" __q{len(quotes) - 1}__ "

    text = _QUOTE_RE.sub(q, text)
    text = text.lower()
    parens = []

    def p(m):
        parens.append(m.group(1))
        return f" __p{len(parens) - 1}__ "

    text = _PAREN_RE.sub(p, text)
    text = re.sub(r"(?<=\w)'s\b", "'s", text)
    text = text.replace("can't", "cannot").replace("won't", "will not").replace("n't", " not")
    text = re.sub(r"\s+", " ", text).strip()
    return text, Ctx(quotes, parens, [])


# =============================================================================
# Outcome
# =============================================================================
REASON_PATTERNS = [
    (r"account[ -]takeovers?", "ACCOUNT_TAKEOVER"),
    (r"mule activity|mule", "MULE_ACTIVITY"),
    (r"social[ -]engineering(?: scams?)?", "SOCIAL_ENGINEERING_SCAM"),
    (r"card[ -]testing", "CARD_TESTING"),
    (r"dormant[ -]reactivations?|dormant account reactivation", "DORMANT_REACTIVATION"),
    (r"no fraud reason|without (?:a|any) fraud reason|no reason", "NONE"),
]
DECISION_RE = re.compile(r"\b(declin(?:e|es|ed|ing)|hold(?:s|ing)?|held|approv(?:e|es|ed|ing))\b")


def extract_outcome(t: str):
    spans = []
    # reason
    reason = None
    for pat, code in REASON_PATTERNS:
        m = re.search(r"\b(?:as (?:an? |the )?|with |for )?(?:" + pat + r")\b", t)
        if m:
            reason = code
            spans.append(m.span())
            break
    # decision: pick the occurrence closest before/after the reason phrase
    cands = list(DECISION_RE.finditer(t))
    if not cands:
        raise ParseError("no decision")
    if reason is not None and spans:
        rpos = spans[0][0]
        m = min(cands, key=lambda c: abs(c.start() - rpos))
    else:
        m = cands[0]
    w = m.group(1)
    decision = "DECLINE" if w.startswith("declin") else "HOLD" if w.startswith(("hold", "held")) else "APPROVE"
    # decision span: word + trailing filler like "it for the analysts"
    dm = re.compile(r"(?:(?:then|and|should|we|you|must|to|be|is|gets?|got)\s+)*" + re.escape(w) +
                    r"(?:\s+(?:it|this|the|that|one|payment|transaction|event|transfer|for|analysts?|"
                    r"analyst's|review|desk|them|back|up|over))*").search(t, max(0, m.start() - 30))
    if dm and dm.start() <= m.start():
        spans.append(dm.span())
    else:
        spans.append(m.span())
    # freeze
    freeze = False
    fm = re.search(r"(?:,?\s*(?:and|also|then)\s+)*(?:also\s+)?freez\w*(?:\s+(?:the|this|their|its))?(?:\s+(?:customer's\s+)?account)?", t)
    if fm:
        freeze = True
        spans.append(fm.span())
    # stop
    stop = None
    sm = re.search(r"(?:\b(?:and|then|so)\s+)?(?:[\w']+\s+){0,5}?(?:any |no )?(?:further|more|other|later) rules?\b", t)
    if sm and not re.search(r"\b(keep|continue)\b", sm.group(0)):
        stop = True
        spans.append(sm.span())
    else:
        sm = re.search(r"(?:\b(?:and|then|so)\s+)?(?:[\w']+\s+){0,5}?(?:the rest|remaining rules|the remaining ones|"
                       r"rest of the rules|the others)\b", t)
        if sm:
            stop = False
            spans.append(sm.span())
        else:
            sm = re.search(r"(?:\b(?:and|then|so)\s+)?\b(?:keep|continue) (?:checking|evaluating|going)(?: on)?\b", t)
            if sm:
                stop = False
                spans.append(sm.span())
    if reason is None:
        raise ParseError("no reason")
    return decision, reason, freeze, stop, spans


LEAD_FILLER = re.compile(
    r"^(?:(?:if|when|whenever|where|in case|provided that|given that|then|and|so|also|"
    r"once that matches|once it matches|once this matches|if that matches|if it matches|"
    r"in that case|if so|should|(?:this|it|the rule|this rule) (?:applies|is for|holds|fires|triggers)(?: only)?(?: (?:when|if))?|for any event|for a payment|for any payment|this rule)\b[\s,:]*)+")
TRAIL_FILLER = re.compile(r"(?:[\s,;:]*\b(?:then|and|so|if so|in that case|in which case))+[\s,;:.]*$")


def isolate_condition(t: str, spans):
    spans = sorted(spans)
    pieces = []
    pos = 0
    for a, b in spans:
        if a > pos:
            pieces.append(t[pos:a])
        pos = max(pos, b)
    pieces.append(t[pos:])
    cands = []
    for p in pieces:
        for s in re.split(r"(?<!\d)\.(?:\s|$)", p):
            s = s.strip(" ,;:.")
            s = LEAD_FILLER.sub("", s).strip(" ,;:.")
            s = TRAIL_FILLER.sub("", s).strip(" ,;:.")
            if s:
                cands.append(s)
    if not cands:
        return ""
    return max(cands, key=len)


# =============================================================================
# Value lists & tokens
# =============================================================================
ENUM_WORDS = {
    # rails
    "npsb": "NPSB", "beftn": "BEFTN", "rtgs": "RTGS", "internal": "INTERNAL",
    # segments
    "student": "STUDENT", "students": "STUDENT", "salaried": "SALARIED", "business": "BUSINESS",
    "businesses": "BUSINESS", "elderly": "ELDERLY", "expat_family": "EXPAT_FAMILY",
    "expat family": "EXPAT_FAMILY", "expat families": "EXPAT_FAMILY", "expat-family": "EXPAT_FAMILY",
    "general": "GENERAL",
    # entry
    "online": "ONLINE", "pos": "POS", "point of sale": "POS", "point-of-sale": "POS",
    # verdict
    "fraud": "FRAUD", "legit": "LEGIT", "legitimate": "LEGIT",
}
AGE_WORDS = {"18-25": "18-25", "26-35": "26-35", "36-45": "36-45", "46-59": "46-59", "60+": "60+",
             "18 to 25": "18-25", "26 to 35": "26-35", "36 to 45": "36-45", "46 to 59": "46-59",
             "60 or more": "60+", "60 or older": "60+", "60 and over": "60+", "60 plus": "60+"}

_ITEM = (r"(?:the number -?\d+|the string __q\d+__|__q\d+__|-?\d+|true|false|null|"
         r"expat famil(?:y|ies)|point of sale|[a-z][a-z0-9_+\-]*)")
_LIST_TAIL = re.compile(r"(?:\s*(?:,|, or|, and| or| and)\s+" + _ITEM + r")+")

LIST_INTRO = re.compile(
    r"\b(one of|none of|any of)(?:\s+(?:these|the following|the values|the words|the texts|the strings|"
    r"these values|these words|these texts|the list))?(?:\s*,?\s*ignoring case)?\s*:?\s*")


def protect_lists(t: str, ctx: Ctx) -> str:
    """Replace a value list after 'one of' / 'none of' / 'any of these' with __lN__."""
    out = []
    pos = 0
    for m in LIST_INTRO.finditer(t):
        if m.start() < pos:
            continue
        rest = t[m.end():]
        # empty list wording
        em = re.match(r"(?:an )?empty list(?: of values)?(?:,? which is (?:never|always) true)?", rest)
        if em:
            ctx.lists.append([])
            out.append(t[pos:m.start()] + m.group(1) + " ")
            out.append(f" __l{len(ctx.lists) - 1}__ ")
            pos = m.end() + em.end()
            continue
        first = re.match(_ITEM, rest)
        if not first:
            continue
        # only quoted / numeric / known-enum items are list members
        end = first.end()
        items = [first.group(0)]
        tail = _LIST_TAIL.match(rest, end)
        if tail:
            for im in re.finditer(_ITEM, tail.group(0)):
                if im.group(0) in ("or", "and"):
                    continue
                items.append(im.group(0))
            # keep only a prefix of items that look like values
        good = []
        consumed_items = 0
        for it in items:
            if _looks_value(it):
                good.append(it)
                consumed_items += 1
            else:
                break
        if not good:
            continue
        # recompute end: consume text up to the last good item
        cut = _span_of_items(rest, consumed_items)
        ctx.lists.append(good)
        out.append(t[pos:m.start()] + m.group(1) + " ")
        out.append(f" __l{len(ctx.lists) - 1}__ ")
        pos = m.end() + cut
    out.append(t[pos:])
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _looks_value(it: str) -> bool:
    if it.startswith(("__q", "the number", "the string")):
        return True
    if re.fullmatch(r"-?\d+", it) or it in ("true", "false", "null"):
        return True
    if it in ENUM_WORDS or it in AGE_WORDS or it.upper() in AGE_BANDS:
        return True
    return False


def _span_of_items(rest: str, n: int) -> int:
    cnt = 0
    for m in re.finditer(_ITEM, rest):
        if m.group(0) in ("or", "and"):
            continue
        cnt += 1
        if cnt == n:
            return m.end()
    return 0


def parse_value(tok: str, ctx: Ctx, enum_hint=None):
    tok = tok.strip()
    m = re.fullmatch(r"the string __q(\d+)__", tok)
    if m:
        return ctx.quotes[int(m.group(1))]
    m = re.fullmatch(r"__q(\d+)__", tok)
    if m:
        return ctx.quotes[int(m.group(1))]
    m = re.fullmatch(r"(?:the number )?(-?\d+)", tok)
    if m:
        return int(m.group(1))
    if tok == "true":
        return True
    if tok == "false":
        return False
    if tok == "null":
        return None
    if tok in AGE_WORDS:
        return AGE_WORDS[tok]
    if tok in ENUM_WORDS:
        return ENUM_WORDS[tok]
    if tok.upper() in AGE_BANDS:
        return tok.upper()
    return tok.upper()


# =============================================================================
# Boolean structure
# =============================================================================
FILLERS = [
    r"\bon top of (?:both of |all of |each of )?(?:those|that|these|this|them|all that|it|all this)\b",
    r"\bin addition(?: to (?:that|those|this|these|both|both of those))?\b",
    r"\bas well as (?:that|those|this)\b",
    r"\badditionally\b", r"\bfurthermore\b", r"\bmoreover\b", r"\bbesides that\b",
    r"\bat the same time\b", r"\bon top\b",
]
NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "both": 2}

GROUP_INTRO = re.compile(
    r"^(?P<intro>(?:(?:all|each|every|any|either|both|at least one|one|none)(?: one)? of (?:these|the following|the next|"
    r"the conditions|those)(?: (?:\w+ ){0,4}?\w+)?|"
    r"(?:the following|these|all these)(?: (?:\w+ ){0,4}?\w+)?|"
    r"(?:two|three|four|five|six|seven|\d) (?:things|conditions|checks|facts)(?: (?:\w+ ){0,5}?\w+)?))\s*:\s*(?P<rest>.*)$")


def _tokens(s):
    return re.findall(r"__[a-z]\d+__|[\w'+\-%]+|[,;:]", s)


def split_top(s: str, word: str):
    """Split s on top-level occurrences of `word` ('and'/'or'), depth-aware wrt
    both/either groups. Commas before the word are removed."""
    toks = _tokens(s)
    parts, cur = [], []
    stack = []
    i = 0
    while i < len(toks):
        tk = toks[i]
        if tk == "both":
            stack.append("and")
        elif tk == "either":
            stack.append("or")
        elif tk in ("and", "or"):
            if stack and stack[-1] == tk:
                stack.pop()
                cur.append(tk)
                i += 1
                continue
            if not stack and tk == word:
                parts.append(cur)
                cur = []
                i += 1
                continue
        cur.append(tk)
        i += 1
    parts.append(cur)
    out = []
    for p in parts:
        while p and p[-1] in (",", ";"):
            p = p[:-1]
        while p and p[0] in (",", ";"):
            p = p[1:]
        out.append(_join(p))
    return [o for o in out if o]


def split_list(s: str):
    """Split a spoken list 'A, B, and C' / 'A; B; or C' at top level."""
    toks = _tokens(s)
    parts, cur, stack = [], [], []
    sep = ";" if ";" in toks else ","
    for tk in toks:
        if tk == "both":
            stack.append("and")
        elif tk == "either":
            stack.append("or")
        elif tk in ("and", "or") and stack and stack[-1] == tk:
            stack.pop()
        if tk == sep and not stack:
            parts.append(cur)
            cur = []
            continue
        cur.append(tk)
    parts.append(cur)
    out = []
    for p in parts:
        while p and p[0] in ("and", "or", ",", ";", "also", "plus"):
            p = p[1:]
        if p:
            out.append(_join(p))
    return out


def _join(toks):
    s = " ".join(toks)
    return re.sub(r"\s+([,;:])", r"\1", s).strip()


def _strip(s: str) -> str:
    s = s.strip(" ,;:.")
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"^(?:and|also|that|then|plus|if|when|where|while|,)\s+", "", s).strip(" ,;:.")
    return s


def parse_condition(s: str, ctx: Ctx, depth=0):
    s = _strip(s)
    if depth > 12:
        raise ParseError("too deep")
    # empty groups
    if re.match(r"^all of an empty (?:list|group|set) of conditions", s):
        return {"all": []}
    if re.match(r"^(?:any|either|at least one)(?: one)? of an empty (?:list|group|set) of conditions", s):
        return {"any": []}
    m = re.match(r"^it(?: is|'s| was) not (?:the case|true) that\s+(.*)$", s)
    if m:
        return {"not": parse_condition(m.group(1), ctx, depth + 1)}
    m = GROUP_INTRO.match(s)
    if not m:
        cm = re.match(r"^(?P<intro>(?:[\w']+ ){0,9}?[\w']+)\s*:\s*(?P<rest>.+)$", s)
        if cm and re.search(r"\b(?:these|following|things|conditions|checks|together|facts)\b", cm.group("intro")) \
                and not re.search(r"__l\d+__", cm.group("intro")):
            m = cm
    if m:
        intro, rest = m.group("intro"), m.group("rest")
        is_any = bool(re.search(r"\b(any|either|at least one|one of)\b", intro)) and not re.search(r"\ball\b", intro)
        items = split_list(rest)
        want = None
        nm = re.search(r"\b(two|three|four|five|six|seven|\d)\b", intro)
        if nm:
            want = NUMBER_WORDS.get(nm.group(1)) or int(nm.group(1))
        if len(items) == 1:
            alt = split_top(rest, "or" if is_any else "and")
            if len(alt) > 1:
                items = alt
        if want and len(items) != want:
            ctx.confident = False
        kids = [parse_condition(x, ctx, depth + 1) for x in items]
        return {"any": kids} if is_any else {"all": kids}
    if s.startswith("both "):
        parts = split_top(s[5:], "and")
        inner = _first_pair(s[5:], "and")
        if inner:
            l, r = inner
            rest_parts = split_top(r, "and")
            if len(rest_parts) > 1 or len(split_top(r, "or")) > 1:
                # 'both A and B, and C' -> handled by top-level split below
                pass
            else:
                return {"all": [parse_condition(l, ctx, depth + 1), parse_condition(r, ctx, depth + 1)]}
    if s.startswith("either "):
        inner = _first_pair(s[7:], "or")
        if inner:
            l, r = inner
            if len(split_top(r, "and")) == 1 and len(split_top(r, "or")) == 1:
                return {"any": [parse_condition(l, ctx, depth + 1), parse_condition(r, ctx, depth + 1)]}
    # top-level conjunction / disjunction
    parts = split_top(s, "and")
    if len(parts) > 1:
        parts = _merge_dangling(parts)
        if len(parts) > 1:
            return {"all": [parse_condition(p, ctx, depth + 1) for p in parts]}
    parts = split_top(s, "or")
    if len(parts) > 1:
        parts = _merge_dangling(parts)
        if len(parts) > 1:
            return {"any": [parse_condition(p, ctx, depth + 1) for p in parts]}
    # a top-level comma list without intro ('A, B, and C' was handled by 'and')
    if s.startswith(("both ", "either ")):
        return parse_condition(s.split(" ", 1)[1], ctx, depth + 1)
    return parse_leaf(s, ctx)


def _first_pair(s, word):
    """For 'A and B' after both/either: split at the matching top-level word."""
    parts = split_top(s, word)
    if len(parts) == 2:
        return parts[0], parts[1]
    if len(parts) > 2:
        return parts[0], f" {word} ".join(parts[1:])
    return None


def _merge_dangling(parts):
    """'... is 2 or more' splits wrongly on 'or' in 'N or more/less'; re-merge."""
    out = []
    for p in parts:
        if out and re.match(r"^(?:more|less|fewer|older|younger|over|null|missing)\b", p):
            out[-1] = out[-1] + " or " + p
        elif out and re.search(r"\b(?:missing|null)$", out[-1]) and re.match(r"^(?:null|missing)\b", p):
            out[-1] = out[-1] + " or " + p
        else:
            out.append(p)
    return out


# =============================================================================
# Leaves
# =============================================================================
NUM = r"(?:the number\s+)?(-?\d+)"
UNIT = r"(?:\s+(?:taka|tk|bdt|minutes?|mins?|times?|days?|hours?|percent|per cent|%|of them|ago|old|"
UNIT += r"outgoing payments?|payments?|transfers?|logins?|log-?ins?|attempts?|failed logins?|cash-?outs?|"
UNIT += r"mfs cash-?outs?|card payments?|bill payments?|different \w+|distinct \w+|separate \w+|accounts?|"
UNIT += r"agents?|devices?|customers?|people|senders?|payers?))*"

CMP_PATTERNS = [
    ("lte", re.compile(r"\bno more than\s+" + NUM + UNIT)),
    ("gte", re.compile(r"\bno less than\s+" + NUM + UNIT)),
    ("gte", re.compile(r"\bat least\s+" + NUM + UNIT)),
    ("lte", re.compile(r"\bat most\s+" + NUM + UNIT)),
    ("gt", re.compile(r"\bmore than\s+" + NUM + UNIT)),
    ("gt", re.compile(r"\bgreater than\s+" + NUM + UNIT)),
    ("lt", re.compile(r"\b(?:less|fewer) than\s+" + NUM + UNIT)),
    ("gte", re.compile(NUM + UNIT + r"\s+or[ -](?:more|greater|higher|above|longer|older)\b")),
    ("lte", re.compile(NUM + UNIT + r"\s+or[ -](?:less|fewer|lower|below|shorter|sooner|younger)\b")),
]
FILTER_PREFIX = re.compile(r"\b(?:payments?|transfers?|cash-?outs?|cash outs?|cashouts?|charges?|purchases?|transactions?|"
                           r"withdrawals?|ones)\s+(?:each\s+)?(?:of|worth|for|amounting to|with an amount of|with amounts? of|"
                           r"of amount|valued at|sized|that were|that are|which were)\s*$")


@dataclass
class Cmp:
    op: str
    value: object
    span: tuple
    unit: str = ""


def find_comparators(s: str, ctx: Ctx):
    found = []
    taken = []
    for op, rx in CMP_PATTERNS:
        for m in rx.finditer(s):
            a, b = m.span()
            if any(not (b <= x or a >= y) for x, y in taken):
                continue
            taken.append((a, b))
            unit = m.group(0)
            found.append(Cmp(op, int(m.group(1)), (a, b), unit))
    found.sort(key=lambda c: c.span[0])
    return found


EQ_TAIL = re.compile(
    r"\b(?:is|are|was|were|equals|equal to|is equal to|=|matches|reads|says|is exactly|is set to|"
    r"comes out as|is the value)\s+(?P<v>the number -?\d+|the string __q\d+__|__q\d+__|-?\d+|true|false|null|"
    r"__l\d+__|[a-z][a-z0-9_+\-]*(?: famil(?:y|ies))?)\s*(?:taka|minutes?|days?)?$")
_ENUM_ALT = (r"npsb|beftn|rtgs|internal|students?|salaried|business|elderly|expat[ _-]famil(?:y|ies)|general|online|pos|"
             r"point of sale|fraud|legit|18-25|26-35|36-45|46-59|60\+")
NEQ_RE = re.compile(
    r"\b(?:is|are|was|were)?\s*(?:not equal to|something other than|anything other than|different from|"
    r"not the same as|other than)\s+(?P<v>the number -?\d+|the string __q\d+__|__q\d+__|-?\d+|true|false|null|"
    r"(?:" + _ENUM_ALT + r"))(?![\w'])")
IN_RE = re.compile(r"\b(?:is|are|was|were)?\s*(?:one of|any of)\s*(?:these|the following)?\s*:?\s*(?P<l>__l\d+__)")
NOTIN_RE = re.compile(r"\b(?:is|are|was|were)?\s*none of\s*(?:these|the following)?\s*:?\s*(?P<l>__l\d+__)")
CONTAINS_RE = re.compile(r"\b(?:contains?|includes?|mentions?|has)\s+(?:any of|one of)\s*(?:these|the following)?"
                         r"\s*,?\s*(?:ignoring case)?\s*:?\s*(?P<l>__l\d+__)")
CONTAINS_ONE_RE = re.compile(r"\b(?:contains?|includes?|mentions?)\s+(?:the (?:word|text|string) )?(?P<v>__q\d+__)"
                             r"(?:\s*,?\s*ignoring case)?")
MISSING_RE = re.compile(r"\b(?:is|are|was)?\s*(?:missing-or-null|missing or null|null or missing|missing|absent or null|not set|empty or missing)\b")


def _list_values(lid: str, ctx: Ctx, fact: str | None = None):
    idx = int(lid[3:-2])
    return [parse_value(x, ctx) for x in ctx.lists[idx]]


def parse_leaf(s: str, ctx: Ctx):
    s = _strip(s)
    if not s:
        ctx.confident = False
        return {"fact": UNKNOWN_FACT, "op": "is_missing", "value": None, "_bad": True}
    # 1. special age-band statements before numeric comparators
    m = re.search(r"\baged?\s+(18-25|26-35|36-45|46-59|60\+|60 or[ -](?:more|older|over)|60 and (?:over|older)|"
                  r"18 to 25|26 to 35|36 to 45|46 to 59)", s)
    if m and not re.search(r"\bage band\b.*\b(?:one of|none of)\b", s):
        v = parse_value(m.group(1).replace("or-", "or ").replace("or older", "or more").replace("or over", "or more")
                        .replace("and over", "or more").replace("and older", "or more"), ctx)
        neg = bool(re.search(r"\b(?:not|never)\b", s[:m.start()]))
        return {"fact": "event.customer.age_band", "op": "neq" if neg else "eq", "value": v}
    op, value, rest = None, None, s
    # 2. operators with lists / strings
    for rx, o in ((CONTAINS_RE, "contains_any"), (NOTIN_RE, "not_in"), (IN_RE, "in")):
        mm = rx.search(s)
        if mm:
            op, value = o, _list_values(mm.group("l"), ctx)
            rest = s[:mm.start()] + " " + s[mm.end():]
            break
    if op is None:
        mm = CONTAINS_ONE_RE.search(s)
        if mm:
            op, value = "contains_any", [parse_value(mm.group("v"), ctx)]
            rest = s[:mm.start()] + " " + s[mm.end():]
    if op is None:
        mm = MISSING_RE.search(s)
        if mm and re.search(r"missing|null|absent|not set", mm.group(0)):
            op, value = "is_missing", None
            rest = s[:mm.start()] + " " + s[mm.end():]
    if op is None:
        mm = NEQ_RE.search(s)
        if mm:
            op, value = "neq", parse_value(mm.group("v"), ctx)
            rest = s[:mm.start()] + " " + s[mm.end():]
    filt = None
    unit = ""
    if op is None:
        cmps = find_comparators(s, ctx)
        main = None
        for c in cmps:
            pre = s[:c.span[0]]
            if FILTER_PREFIX.search(pre) and filt is None:
                filt = c
            else:
                main = main or c
        if main is None and filt is not None and len(cmps) == 1:
            main, filt = filt, None
        if main is not None:
            op, value, unit = main.op, main.value, main.unit
            a, b = main.span
            rest = s[:a] + " __cmp__ " + s[b:]
        if filt is not None:
            a, b = filt.span
            rest = rest.replace(s[a:b], " ", 1)
    if op is None:
        mm = EQ_TAIL.search(s)
        if mm:
            op, value = "eq", parse_value(mm.group("v"), ctx)
            if mm.group("v").startswith("__l"):
                op, value = "in", _list_values(mm.group("v"), ctx)
            rest = s[:mm.start()]
    if op is None:
        mm = re.search(r"(?P<v>__q\d+__)\s*$", s)
        if mm:
            op, value = "eq", parse_value(mm.group("v"), ctx)
            rest = s[:mm.start()]
    fr = Frame(rest, s, unit, filt, ctx)
    fact, op, value = fr.resolve(op, value)
    if fact is None:
        ctx.confident = False
        log.warning("unresolved leaf: %r", s)
        return {"fact": UNKNOWN_FACT, "op": op or "eq", "value": value, "_bad": True}
    return {"fact": fact, "op": op, "value": value}


# ---------------------------------------------------------------------------
TYPE_NOUNS = [
    (r"outgoing payments?|outgoing transactions?|payments? out|money-out events?", OUT_TYPES),
    (r"mfs cash-?outs?|mfs cash outs?|cash-?outs?|cash outs?|cashouts?|mfs withdrawals?", ("MFS_CASHOUT",)),
    (r"card payments?|card transactions?|card txns?|card purchases?|card charges?|charges? on (?:the|this|that) card|"
     r"payments? (?:with|on|using) (?:the|this|that|a) card", ("CARD_TXN",)),
    (r"bill payments?|bills? paid|bill pays?|paid bills?|bills?", ("BILL_PAY",)),
    (r"transfers?|sent money|money sent", ("TRANSFER",)),
    (r"failed to log ?in|failed log-?ins?|log-?ins?|logins?|logged in|log in|sign-?ins?|signed in", ("LOGIN",)),
    (r"device changes?|(?:last |most recently |recently )?changed (?:their |the |his |her )?devices?|moved (?:the account )?to a new device|switched devices?|new device",
     ("DEVICE_CHANGE",)),
    (r"sim swaps?|sim (?:card )?(?:was |got |has been |had been )?(?:last |most recently |recently )?(?:swapped|replaced)|swapped (?:their |the |his |her )?sim(?: card)?|sim replacement|"
     r"sim (?:card )?(?:got )?(?:swapped|replaced)",
     ("SIM_SWAP",)),
    (r"password resets?|password (?:was |got |has been |had been )?(?:last |most recently |recently )?reset|reset (?:their |the |his |her )?password", ("PASSWORD_RESET",)),
    (r"beneficiary adds?|added (?:\w+ )?(?:as a )?beneficiar\w*|beneficiar\w* add\w*|saved (?:\w+ )?(?:as a )?(?:payee|beneficiar\w*)",
     ("BENEFICIARY_ADD",)),
    (r"salary credits?|salar(?:y|ies)", ("SALARY_CREDIT",)),
    (r"incoming remittances?|remittances?", ("REMITTANCE_IN",)),
]


_TYPE_ALT = None


def protect_type_lists(s: str) -> str:
    """'transfers or MFS cash-outs', 'logged in or made transfers', 'city or district':
    glue the inner or/and so the boolean splitter does not cut a fact phrase."""
    global _TYPE_ALT
    if _TYPE_ALT is None:
        alt = "|".join("(?:" + p + ")" for p, _ in TYPE_NOUNS)
        _TYPE_ALT = re.compile(r"\b((?:" + alt + r"))((?:\s*,\s*|\s+)(?:or|and)\s+(?:made |did |sent |paid )?(?:an? )?)(?=(?:" + alt + r")\b)")
    prev = None
    while prev != s:
        prev = s
        s = _TYPE_ALT.sub(lambda m: m.group(1) + " " + m.group(2).strip(" ,").replace("or", "or_").replace("and", "and_") + " ", s)
    s = re.sub(r"\b(city|town) or (district|area|region)\b", r"\1_or_\2", s)
    return s


def detect_types(s: str):
    found = []
    spans = []
    for pat, types in TYPE_NOUNS:
        for m in re.finditer(r"\b(?:" + pat + r")\b", s):
            if any(not (m.end() <= a or m.start() >= b) for a, b in spans):
                continue
            spans.append(m.span())
            for t in types:
                if t not in found:
                    found.append(t)
    return found, spans


class Frame:
    def __init__(self, rest, full, unit, filt, ctx):
        self.ctx = ctx
        # expand parentheticals (they carry the event-type lists)
        def px(m):
            return " " + ctx.parens[int(m.group(1))] + " "
        self.full = re.sub(r"__p(\d+)__", px, full)
        self.rest = re.sub(r"__p(\d+)__", px, rest)
        self.unit = unit or ""
        self.filt = filt
        self.text = self.rest + " " + self.unit
        types, spans = detect_types(self.text)
        self.types = types
        # text without type nouns (for key detection)
        t = self.text
        for a, b in sorted(spans, reverse=True):
            t = t[:a] + " " + t[b:]
        self.notypes = t
        self.window = None
        wm = (re.search(r"\b(\d+) minutes? (?:before|prior|up to|leading up|preceding|ending)", self.text) or
              re.search(r"\b(?:last|past|previous|preceding|prior) (\d+) minutes?", self.text) or
              re.search(r"\b(\d+)-minute (?:window|period)", self.text) or
              re.search(r"\bwindow of (\d+) minutes?", self.text))
        if wm:
            self.window = int(wm.group(1))
        x = self.text
        self.inc = None
        if re.search(r"\b(?:not (?:includ|count)\w*|excluding|without counting|leaving out|other than) this\b", x):
            self.inc = False
        elif re.search(r"\b(?:including|includes|include|counting|plus|together with|along with|as well as) (?:this|the current)\b"
                       r"|\bthis one (?:too|included|counts|as well|also)|\bup to and including\b|\band this one\b", x):
            self.inc = True

    def has(self, pat, s=None):
        return re.search(pat, s if s is not None else self.text) is not None

    # ---- aggregate --------------------------------------------------------
    def agg(self):
        x = self.text
        if self.has(r"\b(?:minutes?|mins?)\b.*\b(?:ago|since|passed|elapsed)\b|\b(?:ago|since)\b.*\bminutes?\b|"
                    r"\bhow (?:long|many minutes)\b|\bminutes? (?:ago|since|have|has|had)\b|\bfull minutes\b|\bwhole minutes\b"):
            return "mins_since"
        if self.has(r"\b(?:different|distinct|separate|unique)\b"):
            return "distinct"
        if self.has(r"\b(?:largest|biggest|highest|maximum|max|single largest|largest single)\b"):
            return "max"
        if self.has(r"\b(?:total|sum|combined|altogether|added up|add up|in total|summed|cumulative)\b"):
            return "sum"
        if self.has(r"\b(?:number of|how many|count of|times|count)\b") or (self.window is not None):
            return "count"
        if self.has(r"\b(?:latest|last|most recent|previous|prior|earlier)\b") and \
                self.has(r"\b(?:memo|note|method|new device|device (?:it|they) (?:moved|changed|switched) to)\b"):
            return "last"
        return None

    def key(self):
        x = self.notypes
        if self.has(r"\b(?:same|this|that|the) card\b|\bcard\b", x):
            return "card"
        if self.has(r"\bdevice\b", x):
            return "device"
        if self.has(r"\b(?:payee|recipient|receiving account|counterparty|beneficiary|receiver|destination account|"
                    r"to (?:this|the same|that) account)\b", x):
            return "payee"
        if self.has(r"\baccount\b", x):
            return "account"
        if self.has(r"\b(?:customer|they|their|them|he|she|his|her|person|user|client)\b", x):
            return "customer"
        return None

    def login_filter(self):
        if self.has(r"\b(?:fail\w*|unsuccessful|wrong|bad|incorrect)\b"):
            return "fail"
        if self.has(r"\b(?:succe\w*|successfully|worked|good)\b"):
            return "success"
        return None

    # ---- resolution -------------------------------------------------------
    def resolve(self, op, value):
        agg = self.agg()
        types = set(self.types)
        x = self.text

        # explicit undefined things
        if self.has(r"\b(?:risk score|score|velocity score|model|probability|rating)\b"):
            return UNKNOWN_FACT, op or "eq", value

        # --- built-ins with minute semantics
        if agg == "mins_since":
            if "BENEFICIARY_ADD" in types or self.has(r"\bbeneficiar|\bsaved\b|\badded\b"):
                return self._bool_or("counterparty.mins_since_beneficiary_add", op, value)
            cands = []
            if "SIM_SWAP" in types:
                cands.append("f.mins_since_sim_swap")
            if "DEVICE_CHANGE" in types:
                cands.append("f.mins_since_device_change")
            if "PASSWORD_RESET" in types:
                cands.append("f.mins_since_reset")
            if "LOGIN" in types:
                lf = self.login_filter()
                cands.append("f.mins_since_fail" if lf == "fail" else "f.mins_since_login")
            if types & set(OUT_TYPES) and len(types & set(OUT_TYPES)) >= 3:
                cands.append("f.mins_since_out")
            if len(cands) == 1:
                return self._num(cands[0], op, value)
            if not cands:
                return UNKNOWN_FACT, op, value
            self.ctx.confident = False
            return self._num(cands[0], op, value)

        # --- features by frame
        if agg in ("count", "distinct", "sum", "max") and (types or self.window is not None):
            name = self.match_feature(agg, types)
            return (name or UNKNOWN_FACT), op, value

        if agg == "last":
            return self.match_last(op, value)

        return self.match_simple(op, value)

    def _num(self, fact, op, value):
        return fact, op, value

    def _bool_or(self, fact, op, value):
        return fact, op, value

    def match_feature(self, agg, types):
        cands = []
        for spec in FEATURES.values():
            if spec.agg != agg:
                continue
            if set(spec.types) != types:
                continue
            if spec.window is not None and self.window is not None and spec.window != self.window:
                continue
            if spec.window is not None and self.window is None:
                continue
            cands.append(spec)
        if not cands:
            # 'transfers' + 'MFS' could be mis-detected; nothing else to try
            return None
        # filters
        lf = self.login_filter() if "LOGIN" in types else None
        big = None
        if self.filt is not None:
            big = (self.filt.op, self.filt.value)
        newp = self.has(r"\bnever (?:paid|sent|been paid)|\bnew payees?|\bfirst[- ]time payees?|\bnot paid before|"
                        r"\bhad not paid|\bhadn't paid|\bnever (?:been )?paid before")

        def filt_ok(spec):
            f = spec.filt
            if f is None:
                if lf == "fail" or big is not None or newp:
                    return False
                return True
            path, fop, fval = f
            if path == ("success",):
                return (lf == "fail") == (fval is False) and lf is not None
            if path == ("amount",):
                if big is None:
                    return False
                bop, bval = big
                return bval == fval and ((fop == "gte" and bop in ("gte",)) or (fop == "lte" and bop in ("lte",)))
            if path == ("counterparty", "first_seen"):
                return bool(newp)
            return False

        c2 = [c for c in cands if filt_ok(c)]
        if c2:
            cands = c2
        else:
            return None
        key = self.key()
        if key is not None:
            c3 = [c for c in cands if c.key == key]
            if c3:
                cands = c3
            elif len(cands) == 1 and key in ("customer", "account"):
                # customer vs account phrasing is interchangeable for one-account customers
                pass
            else:
                return None
        if len(cands) > 1:
            inc = self.inc if self.inc is not None else False
            c4 = [c for c in cands if c.include_current == inc]
            if c4:
                cands = c4
        if len(cands) > 1:
            self.ctx.confident = False
        return cands[0].name

    def match_last(self, op, value):
        types = set(self.types)
        if self.has(r"\bmemo|\bnote\b|\bmessage\b|\bdescription\b|\bwrote\b"):
            if types == {"TRANSFER"}:
                return "f.last_memo", op, value
            if types == {"TRANSFER", "MFS_CASHOUT"}:
                return "f.last_out_memo", op, value
            return UNKNOWN_FACT, op, value
        if self.has(r"\bmethod\b|\bhow\b") and "PASSWORD_RESET" in types:
            return "f.last_reset_method", op, value
        if self.has(r"\bnew device\b|\bdevice (?:it|they|the account) (?:moved|changed|switched) to\b|\bmoved to\b"):
            return "f.new_device", op, value
        return self.match_simple(op, value)

    def match_simple(self, op, value):
        x = self.text
        types = set(self.types)
        # counterparty built-ins
        if self.has(r"\bconfirmed\b|\bfraudster|\bknown fraud|\bflagged as fraud|\bmarked as fraud"):
            return "counterparty.confirmed_fraud", op or "eq", True if op is None else value
        if self.has(r"\bfirst paid\b|\bfirst (?:sent|transferred|payment)\b|\bfirst seen\b|\bfirst time (?:they|the customer|this customer) paid"):
            if self.has(r"\bdate\b") and not self.has(r"\bdays?\b"):
                return "event.counterparty.first_seen", op, value
            if self.has(r"\bdays?\b") or op in ("gt", "gte", "lt", "lte"):
                return "counterparty.first_seen_days", op, value
        if self.has(r"\bnever (?:paid|sent|been paid|transferred)|\bnew payee|\bfirst[- ]time payee|\bnot paid (?:them |this payee |it )?before|"
                    r"\bhas(?: not|n't) paid|\bnever paid|\bpaid (?:them |this payee |it )?before|\balready paid|\bknown payee|\bis new\b|\bpayee is new"):
            neg = self.has(r"\b(?:already paid|paid (?:them |this payee |it )?before|known payee)\b") and not self.has(r"\bnever\b|\bnot\b")
            if op is None:
                return "counterparty.is_new", "eq", (not neg)
            return "counterparty.is_new", op, value
        # percent of monthly average
        if self.has(r"\bpercent|%|per cent|percentage"):
            return "txn.amount_pct_of_monthly_avg", op, value
        if self.has(r"\bbalance\b|\bcould still spend\b|\bavailable\b|\bleft to spend\b|\bcan still spend\b"):
            return "account.balance", op, value
        if self.has(r"\bhour\b|\bo'clock\b|\bclock\b"):
            return "txn.hour", op, value
        if self.has(r"\baverage monthly|\bmonthly average|\bmonthly outgoing|\bavg monthly"):
            return "event.customer.avg_monthly_out", op, value
        if self.has(r"\bhome\b|\busual (?:city|district|place|area|location)"):
            if isinstance(value, str) and op in ("eq", "neq", "in", "not_in", "contains_any") or \
                    (op in ("in", "not_in", "contains_any")):
                return "event.customer.home_geo", op, value
            if op is None:
                neg = self.has(r"\b(?:not|outside|away from|other than|different)\b")
                return "txn.geo_is_home", "eq", (not neg)
            if op == "is_missing":
                return "txn.geo_is_home", op, value
            return "txn.geo_is_home", op, value
        if self.has(r"\bopened\b|\baccount\b.*\bdays? old\b|\baccount (?:is |was )?\d* ?days? old|\baccount age|\bage of the account|\baccount has (?:been open|existed)"):
            return "event.customer.account_age_days", op, value
        if self.has(r"\blast active\b|\binactive\b|\bdormant\b|\blast activity\b|\blast used\b|\bsince .*\bactive\b|\bactive\b"):
            return "event.customer.last_active_days", op, value
        if self.has(r"\bsegment\b") or (op is None and self.has(r"\b(?:students?|salaried|elderly|business(?:es)?|expat famil\w+|general)\b")):
            if op is None:
                m = re.search(r"\b(students?|salaried|elderly|business(?:es)?|expat famil\w+|general)\b", x)
                return "event.customer.segment", "eq", ENUM_WORDS.get(m.group(1), m.group(1).upper())
            return "event.customer.segment", op, value
        if self.has(r"\bage band\b|\bage group\b|\bage bracket\b|\bage\b"):
            return "event.customer.age_band", op, value
        if self.has(r"\brail\b") or (op is None and self.has(r"\b(?:npsb|beftn|rtgs)\b")) or \
                (op is None and self.has(r"\binternal(?:ly)?\b")):
            if op is None:
                m = re.search(r"\b(npsb|beftn|rtgs|internal)", x)
                return "event.rail", "eq", ENUM_WORDS[m.group(1)]
            return "event.rail", op, value
        if self.has(r"\bentry mode\b|\bhow the card was used\b") or (op is None and self.has(
                r"\bonline\b|\bpoint of sale\b|\bpos\b|\bin person\b|\bat a shop\b|\bin a store\b")):
            if op is None:
                return "event.entry_mode", "eq", "ONLINE" if self.has(r"\bonline\b") else "POS"
            return "event.entry_mode", op, value
        if self.has(r"\bmerchant\b|\bshop\b|\bstore\b|\bsells?\b"):
            if self.has(r"\bcountry\b|\bbased\b|\blocated\b|\bfrom\b"):
                return "event.merchant.country", op or "eq", value
            if self.has(r"\bcategory\b|\bsells?\b|\bkind\b|\btype\b|\bwhat\b"):
                return "event.merchant.category", op or "eq", value
            return "event.merchant.id", op or "eq", value
        if self.has(r"\bbiller\b|\bbill category\b|\bkind of bill\b|\bbill (?:is )?for\b|\btype of bill\b|\bbill type\b"):
            return "event.biller_category", op, value
        if self.has(r"\bmemo\b|\bnote\b|\bmessage\b|\bwrote\b|\bdescription\b|\breference text\b"):
            return "event.memo", op, value
        if self.has(r"\bagent\b"):
            return "event.agent_id", op, value
        if self.has(r"\bbank\b") and self.has(r"\bpayee\b|\brecipient\b|\bcounterparty\b|\breceiving\b"):
            return "event.counterparty.bank", op, value
        if self.has(r"\bname\b") and self.has(r"\bpayee\b|\brecipient\b|\bcounterparty\b|\breceiving\b"):
            return "event.counterparty.name", op, value
        if self.has(r"\b(?:payee|recipient|counterparty|receiving)(?:'s)? account\b|\bpaid into\b|\bsent to\b"):
            return "event.counterparty.account_id", op, value
        if self.has(r"\bsource country\b|\bcountry\b.*\bremittance|\bremittance\b.*\bcountry|\bcame from\b"):
            return "event.source_country", op, value
        if self.has(r"\bsalary\b.*\b(?:source|paid|payer|employer)|\bemployer\b|\bwho paid\b"):
            return "event.source", op, value
        if self.has(r"\bcard\b") and not types - {"CARD_TXN"}:
            if op is not None and (isinstance(value, str) or op in ("in", "not_in")):
                return "event.card_id", op, value
        if self.has(r"\bdevice\b"):
            if op is not None and (isinstance(value, (str, list)) or op == "is_missing"):
                return "event.device_id", op, value
        if self.has(r"\bamount\b|\bsum of this\b|\bpays?\b|\bvalue\b|\bsize\b|\bsends?\b|\bworth\b|\btaka\b"):
            return "event.amount", op, value
        if self.has(r"\b(?:geo|city|district|place|location|where)\b|\bmade (?:in|from)\b|\bhappened in\b|\bfrom\b"):
            return "event.geo", op or "eq", value
        if isinstance(value, str) and value in _SEGSET and self.has(r"\bcustomer"):
            return "event.customer.segment", op or "eq", value
        if isinstance(value, list) and value and all(isinstance(v, str) and v in _SEGSET for v in value) and self.has(r"\bcustomer"):
            return "event.customer.segment", op, value
        if self.has(r"\bcustomer(?:'s)? id\b|\bcustomer (?:is|number)\b"):
            return "event.customer.id", op, value
        if self.has(r"\baccount(?:'s)? (?:id|number)\b|\baccount is\b"):
            return "event.account_id", op, value
        if isinstance(value, str) and op in ("eq", "neq") and not types:
            if self.has(r"\baccount\b"):
                return "event.account_id", op, value
            if self.has(r"\bcustomer\b"):
                return "event.customer.id", op, value
        if self.has(r"\btype\b|\bkind of event\b|\bevent is\b|\bit is an?\b|\bit's an?\b|\bthis is an?\b") or (types and op is None):
            if op is None and types:
                if len(types) == 1:
                    return "event.type", "eq", next(iter(types))
                return "event.type", "in", list(self.types)
            return "event.type", op, value
        return None, op, value


# =============================================================================
# Rule + ruleset compile
# =============================================================================
def _clean(cond):
    if "all" in cond:
        return {"all": [_clean(c) for c in cond["all"]]}
    if "any" in cond:
        return {"any": [_clean(c) for c in cond["any"]]}
    if "not" in cond:
        return {"not": _clean(cond["not"])}
    return {"fact": cond["fact"], "op": cond["op"], "value": cond.get("value")}


def _has_bad(cond):
    if "all" in cond:
        return any(_has_bad(c) for c in cond["all"])
    if "any" in cond:
        return any(_has_bad(c) for c in cond["any"])
    if "not" in cond:
        return _has_bad(cond["not"])
    return bool(cond.get("_bad")) or cond.get("op") is None


_SEGSET = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}


def parse_rule_text(text: str):
    """Deterministic parse. Returns (when, decision, reason, freeze, stop, confident)."""
    t, ctx = normalise(text)
    for f in FILLERS:
        t = re.sub(f, " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    decision, reason, freeze, stop, spans = extract_outcome(t)
    cond_text = isolate_condition(t, spans)
    cond_text = re.sub(r"(?<!clock)(?<!time)(?<!hour)(?<!day)(?<!date)(?<!moment),?\s+(?:but only if|only if|provided that|when|if)\s+", " and ", cond_text)
    cond_text = protect_lists(cond_text, ctx)
    cond_text = re.sub(r"\bor (more|less|fewer|greater|higher|lower|older|younger|over|longer|shorter|sooner)\b",
                       r"or-\1", cond_text)
    cond_text = re.sub(r"\b(missing|absent) or null\b", "missing-or-null", cond_text)
    cond_text = protect_type_lists(cond_text)
    cond_text = re.sub(r"\bnull or missing\b", "missing-or-null", cond_text)
    if stop is None:
        ctx.confident = False
        stop = False
    if not cond_text:
        raise ParseError("no condition")
    when = parse_condition(cond_text, ctx)
    confident = ctx.confident and not _has_bad(when)
    if decision != "DECLINE":
        freeze = False
    return _clean(when), decision, reason, freeze, stop, confident


_CACHE: dict[str, tuple] = {}


async def compile_text(text: str):
    if text in _CACHE:
        return _CACHE[text]
    result = None
    try:
        result = parse_rule_text(text) + ("parser",)
    except Exception as e:
        log.warning("parser failed (%s) on %r", e, text)
    if result is None or not result[5]:
        from . import llm
        if llm.available():
            try:
                lr = await llm.translate(text)
                if lr is not None:
                    result = lr + (True, "llm")
            except Exception as e:
                log.warning("llm failed: %s", e)
    if result is None:
        raise ParseError("could not compile rule")
    _CACHE[text] = result
    return result


async def compile_ruleset(rs: dict) -> CompiledRuleset:
    default = rs.get("default") or {}
    rules_in = [r for r in rs.get("rules", []) if r.get("enabled", True)]
    texts = [r.get("text", "") for r in rules_in]
    results = await asyncio.gather(*(compile_text(t) for t in texts), return_exceptions=True)
    out = []
    for r, res in zip(rules_in, results):
        if isinstance(res, Exception):
            # best effort: an uncompilable rule is dropped rather than failing the
            # whole ruleset (a 422 would lose *every* rule of the update).
            log.error("rule %s dropped: %s", r.get("id"), res)
            continue
        when, decision, reason, freeze, stop, confident, source = res
        cr = CompiledRule(id=r["id"], priority=r.get("priority", 0), when=when, decision=decision,
                          reason=reason, freeze=freeze, stop=stop, confident=confident, source=source)
        cr.facts = facts_read(when, [])
        out.append(cr)
    out.sort(key=lambda c: (c.priority, c.id))
    return CompiledRuleset(str(rs.get("version")), default.get("decision", "APPROVE"),
                           default.get("reason", "NONE"), out)
