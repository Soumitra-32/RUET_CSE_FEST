"""Edge-case suite for Night Watch: runs every case against a live server over HTTP
and writes a Markdown report (PASS/FAIL per case, with expected vs actual).

usage: python tests/edge_cases.py [BASE_URL] [--out docs/reports/EDGE_CASE_REPORT.md]

Stdlib only. Every case uses its own fresh session_id, so the suite is repeatable
against a local server or the deployed URL. Expected values come from the official
spec (docs/OFFICIAL_REQUIREMENTS.md); REQ ids are cited per case.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

TIMEOUT_LIMIT_S = 8.0
BD = timezone(timedelta(hours=6))
T0 = datetime(2026, 12, 10, 23, 0, 0, tzinfo=BD)
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
        "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}
CUST2 = dict(CUST, id="C-2")

# Rule texts below are phrasings already verified by tests/test_compiler.py / test_engine.py.
TXT = {
    "hold_big": "If the amount is 10000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
    "freeze_big": "If the amount is 50000 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules.",
    "always_hold": "If all of an empty list of conditions are met, which is always true, hold it as mule activity and keep checking the rest.",
    "always_decline": "If the hour in Dhaka is more than -5, decline it as mule activity and keep checking the rest.",
    "approve_not_small_home": "If it is not the case that both the customer's home city or district is \"Dhaka\" and the amount is less than 1000, approve it with no fraud reason and keep checking the rest.",
    "memo_missing_stop": "If the memo is missing or null, approve it with no fraud reason, and don't check any further rules.",
    "not_home": "If whether the payment was made in the customer's home city or district equals false, hold it as an account takeover and keep checking the rest.",
    "amount_str": "If the amount is equal to the string \"7000\", decline it as mule activity and keep checking the rest.",
    "is_new_num": "If whether the payee is new equals the number 1, decline it as mule activity and keep checking the rest.",
    "empty_in": "If the amount is one of an empty list of values, which is never true, decline it as mule activity and keep checking the rest.",
    "risk_score": "If the customer's risk score is 80 or more, decline it as an account takeover and keep checking the rest.",
    "fraud_payee": "If the payee has been confirmed as a fraudster by the bank's analysts, decline it as mule activity, and keep checking the rest.",
    "out_count": "If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the 10 minutes before this one is 2 or more, hold it for the analysts as an account takeover and keep checking the rest.",
    "low_balance": "If the available balance is less than 5000 Taka, hold it for the analysts with no fraud reason, and keep checking the rest.",
    "first_seen": "If the customer first paid this payee 2 days ago or less, hold it as mule activity and keep checking the rest.",
    "gibberish": "Make the night safe for everyone.",
}


def rule(rid, key, priority=1, enabled=True):
    return {"id": rid, "priority": priority, "enabled": enabled, "text": TXT[key]}


def T(minutes=0, seconds=0):
    return (T0 + timedelta(minutes=minutes, seconds=seconds)).isoformat()


# ---------------------------------------------------------------- HTTP --------
class Resp:
    def __init__(self, status, raw, body, dt):
        self.status, self.raw, self.body, self.dt = status, raw, body, dt

    def get(self, k, default=None):
        return self.body.get(k, default) if isinstance(self.body, dict) else default

    def short(self):
        return f"{self.status} {self.raw[:300].decode('utf-8', 'replace')}"


def http(base, method, path, payload=None):
    if payload is None or isinstance(payload, bytes):
        data = payload
    else:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"content-type": "application/json"})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except Exception as e:  # connection error / timeout
        status, raw = 0, f"<{type(e).__name__}: {e}>".encode()
    dt = time.perf_counter() - t
    try:
        body = json.loads(raw) if raw else None
    except Exception:
        body = None
    return Resp(status, raw, body, dt)


# ---------------------------------------------------------------- context -----
class Ctx:
    def __init__(self, base):
        self.base = base
        self.sid = self.new_sid()
        self.checks = []      # (label, ok, expected, actual)
        self.requests = []    # (desc, Resp)
        self._lock = threading.Lock()

    @staticmethod
    def new_sid():
        return "EC-" + uuid.uuid4().hex[:12]

    # --- sending
    def send(self, ev, path="/decide", method="POST"):
        r = http(self.base, method, path, ev)
        desc = (f"{method} {path} seq={ev.get('seq')} {ev.get('type')}" if isinstance(ev, dict)
                else f"{method} {path} {ev!r:.60}")
        with self._lock:
            self.requests.append((desc, r))
        return r

    def par(self, events, stagger=0.0):
        """Send events concurrently (in list order, `stagger` seconds apart). Returns responses in list order."""
        out = [None] * len(events)

        def go(i, ev):
            out[i] = self.send(ev)
        ths = []
        for i, ev in enumerate(events):
            th = threading.Thread(target=go, args=(i, ev))
            th.start()
            ths.append(th)
            if stagger:
                time.sleep(stagger)
        for th in ths:
            th.join()
        return out

    # --- checks
    def check(self, label, ok, expected, actual):
        self.checks.append((label, bool(ok), expected, actual))
        return ok

    def eq(self, label, expected, actual):
        return self.check(label, expected == actual, expected, actual)

    def expect(self, label, r, status, **fields):
        ok = self.eq(f"{label}: HTTP status", status, r.status)
        for k, v in fields.items():
            ok &= self.eq(f"{label}: {k}", v, r.get(k, "<absent>"))
        return ok

    def err(self, label, r, status, code):
        return self.expect(label, r, status, error=code)

    # --- builders
    def start(self, rules=(), cap=5, bal=100000, bal2=0, default=("APPROVE", "NONE"), sid=None, expect=True):
        ev = {"session_id": sid or self.sid, "seq": 1, "type": "SESSION_START", "ts": T(0), "received_at": T(0),
              "config": {"night_start": T(0), "night_end": "2026-12-11T04:00:00+06:00",
                         "hold_capacity_per_hour": cap, "gap_timeout_ms": 1500,
                         "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": bal},
                                      {"account_id": "A-2", "customer_id": "C-2", "balance": bal2}],
                         "rules": {"version": "R1", "default": {"decision": default[0], "reason": default[1]},
                                   "rules": list(rules)}}}
        r = self.send(ev)
        if expect:
            self.expect("SESSION_START", r, 200, decision="ACK")
        return r

    def env(self, seq, typ, m=1, s=0, sid=None, **fields):
        ev = {"session_id": sid or self.sid, "seq": seq, "type": typ, "ts": T(m, s), "received_at": T(m, s)}
        ev.update(fields)
        return ev

    def tr(self, seq, amount, m=1, s=0, payee="X-9", rail="NPSB", acct="A-1", cust=CUST, first_seen=None,
           memo=None, geo="Dhaka", sid=None, **extra):
        ev = self.env(seq, "TRANSFER", m, s, sid, customer=cust, account_id=acct, amount=amount, rail=rail,
                      device_id="D-1", geo=geo,
                      counterparty={"account_id": payee, "bank": "B", "name": "N", "first_seen": first_seen})
        if memo is not None:
            ev["memo"] = memo
        ev.update(extra)
        return ev

    def card(self, seq, amount, m=1, entry_mode="POS", acct="A-1", cust=CUST):
        return self.env(seq, "CARD_TXN", m, customer=cust, account_id=acct, amount=amount, card_id="K-1",
                        merchant={"id": "M-1", "category": "GROCERY", "country": "BD"}, entry_mode=entry_mode)

    def cashout(self, seq, amount, m=1, acct="A-1", cust=CUST):
        return self.env(seq, "MFS_CASHOUT", m, customer=cust, account_id=acct, amount=amount, agent_id="AG-1",
                        geo="Dhaka")

    def bill(self, seq, amount, m=1, acct="A-1", cust=CUST):
        return self.env(seq, "BILL_PAY", m, customer=cust, account_id=acct, amount=amount,
                        biller_category="ELECTRICITY")

    def salary(self, seq, amount, m=1, s=0, acct="A-1", cust=CUST, sid=None):
        return self.env(seq, "SALARY_CREDIT", m, s, sid=sid, customer=cust, account_id=acct, amount=amount,
                        source="ACME")

    def remit(self, seq, amount, m=1, acct="A-1", cust=CUST):
        return self.env(seq, "REMITTANCE_IN", m, customer=cust, account_id=acct, amount=amount,
                        source_country="AE")

    def verdict(self, seq, ref, v, m=2):
        return self.env(seq, "ANALYST_VERDICT", m, ref_seq=ref, verdict=v)

    def update(self, seq, rules, m=1, default=("APPROVE", "NONE")):
        return self.env(seq, "RULES_UPDATE", m, rules={"version": f"U{seq}",
                        "default": {"decision": default[0], "reason": default[1]}, "rules": list(rules)})

    def login(self, seq, m=1, success=True):
        return self.env(seq, "LOGIN", m, customer=CUST, device_id="D-1", geo="Dhaka", success=success)


# ---------------------------------------------------------------- registry ----
CASES = []


def case(cid, dim, req, title, by_design=None):
    def deco(fn):
        CASES.append({"id": cid, "dim": dim, "req": req, "title": title, "fn": fn, "by_design": by_design})
        return fn
    return deco


# ================================================================ API ==========
@case("API-01", "API", "REQ-API-002", "GET /health returns 200 {\"status\":\"ok\"}")
def _(c):
    r = c.send(None, "/health", "GET")
    c.eq("GET /health: HTTP status", 200, r.status)
    c.eq("GET /health: body", {"status": "ok"}, r.body)


@case("API-02", "API", "REQ-API-002", "HEAD /health and GET /health/ (trailing slash) both return 200")
def _(c):
    c.eq("HEAD /health status", 200, c.send(None, "/health", "HEAD").status)
    c.eq("GET /health/ status", 200, c.send(None, "/health/", "GET").status)


@case("API-03", "API", "REQ-API-009", "Unknown path returns 404 JSON, never crashes", by_design="Spec does not define unknown routes; 404 with a JSON body is our choice.")
def _(c):
    r = c.send(None, "/nope", "GET")
    c.expect("GET /nope", r, 404, error="NOT_FOUND")


@case("API-04", "API", "REQ-VAL-001", "POST /decide with an empty body -> 400 MALFORMED_JSON")
def _(c):
    c.err("empty body", c.send(b""), 400, "MALFORMED_JSON")


@case("API-05", "API", "REQ-API-009", "Every response body is JSON with content-type application/json")
def _(c):
    c.start()
    for label, r in (("ACK", c.send(c.login(2))), ("money", c.send(c.tr(3, 10, m=2))),
                     ("400", c.send(b"{bad")), ("404", c.send(None, "/x", "GET"))):
        c.check(f"{label}: body parses as JSON object", isinstance(r.body, dict), "JSON object", r.short())


# ================================================================ Validation ===
@case("VAL-01", "Validation", "REQ-VAL-001", "Malformed JSON / non-object JSON -> 400 MALFORMED_JSON")
def _(c):
    for raw in (b"{not json", b"[1,2]", b'"hello"', b"null", b"42", b"{\"a\":1"):
        c.err(f"body {raw!r}", c.send(raw), 400, "MALFORMED_JSON")


@case("VAL-02", "Validation", "REQ-VAL-002", "Each envelope field absent -> 400 MISSING_FIELD")
def _(c):
    c.start()
    for k in ("session_id", "seq", "type", "ts", "received_at"):
        e = c.tr(2, 10)
        del e[k]
        c.err(f"no {k}", c.send(e), 400, "MISSING_FIELD")


@case("VAL-03", "Validation", "REQ-VAL-002", "Each envelope field null -> 400 MISSING_FIELD")
def _(c):
    c.start()
    for k in ("session_id", "seq", "type", "ts", "received_at"):
        e = c.tr(2, 10)
        e[k] = None
        c.err(f"{k}=null", c.send(e), 400, "MISSING_FIELD")


@case("VAL-04", "Validation", "REQ-VAL-002", "Type-specific required fields absent or null -> 400 MISSING_FIELD")
def _(c):
    c.start()
    for k in ("customer", "account_id", "amount", "rail", "device_id", "geo", "counterparty"):
        e = c.tr(2, 10)
        del e[k]
        c.err(f"TRANSFER without {k}", c.send(e), 400, "MISSING_FIELD")
    e = c.tr(2, 10)
    e["customer"] = dict(CUST, home_geo=None)
    c.err("customer.home_geo=null", c.send(e), 400, "MISSING_FIELD")
    e = c.tr(2, 10)
    del e["counterparty"]["name"]
    c.err("counterparty.name absent", c.send(e), 400, "MISSING_FIELD")
    e = c.login(2)
    del e["success"]
    c.err("LOGIN without success", c.send(e), 400, "MISSING_FIELD")
    e = c.verdict(2, 1, "FRAUD")
    del e["ref_seq"]
    c.err("ANALYST_VERDICT without ref_seq", c.send(e), 400, "MISSING_FIELD")


@case("VAL-05", "Validation", "REQ-VAL-003", "seq not a positive integer (0, -1, \"2\", true, 2.0) -> 400 INVALID_FIELD")
def _(c):
    c.start()
    for bad in (0, -1, "2", True, 2.5):
        e = c.tr(2, 10)
        e["seq"] = bad
        c.err(f"seq={bad!r}", c.send(e), 400, "INVALID_FIELD")


@case("VAL-06", "Validation", "REQ-VAL-003", "amount not a positive whole number -> INVALID_FIELD; amount null -> MISSING_FIELD")
def _(c):
    c.start()
    for bad in (0, -1, 1.5, True, "10"):
        e = c.tr(2, 10)
        e["amount"] = bad
        c.err(f"amount={bad!r}", c.send(e), 400, "INVALID_FIELD")
    e = c.tr(2, 10)
    e["amount"] = None
    c.err("amount=null", c.send(e), 400, "MISSING_FIELD")


@case("VAL-07", "Validation", "REQ-VAL-003", "Bad enum values (rail, entry_mode, segment, age_band, verdict) -> INVALID_FIELD")
def _(c):
    c.start()
    c.err("rail=SWIFT", c.send(c.tr(2, 10, rail="SWIFT")), 400, "INVALID_FIELD")
    c.err("rail=npsb (case)", c.send(c.tr(2, 10, rail="npsb")), 400, "INVALID_FIELD")
    c.err("entry_mode=ATM", c.send(c.card(2, 10, entry_mode="ATM")), 400, "INVALID_FIELD")
    c.err("segment=VIP", c.send(c.tr(2, 10, cust=dict(CUST, segment="VIP"))), 400, "INVALID_FIELD")
    c.err("age_band=60-70", c.send(c.tr(2, 10, cust=dict(CUST, age_band="60-70"))), 400, "INVALID_FIELD")
    c.err("verdict=MAYBE", c.send(c.verdict(2, 1, "MAYBE")), 400, "INVALID_FIELD")


@case("VAL-08", "Validation", "REQ-VAL-003", "Malformed timestamps (no offset, +00:00, millis, space, impossible date) -> INVALID_FIELD")
def _(c):
    c.start()
    for bad in ("2026-12-10T23:01:00", "2026-12-10T23:01:00+00:00", "2026-12-10T23:01:00.500+06:00",
                "2026-12-10 23:01:00+06:00", "2026-02-30T23:01:00+06:00", "2026-12-10T25:01:00+06:00", 1765386060):
        e = c.tr(2, 10)
        e["ts"] = bad
        c.err(f"ts={bad!r}", c.send(e), 400, "INVALID_FIELD")
    e = c.tr(2, 10)
    e["received_at"] = "yesterday"
    c.err("received_at='yesterday'", c.send(e), 400, "INVALID_FIELD")


@case("VAL-09", "Validation", "REQ-EVT-013", "counterparty.first_seen: key absent -> MISSING_FIELD; bad date -> INVALID_FIELD; null and valid date accepted")
def _(c):
    c.start()
    e = c.tr(2, 10)
    del e["counterparty"]["first_seen"]
    c.err("first_seen absent", c.send(e), 400, "MISSING_FIELD")
    c.err("first_seen='10/12/2026'", c.send(c.tr(2, 10, first_seen="10/12/2026")), 400, "INVALID_FIELD")
    c.err("first_seen='2026-13-01'", c.send(c.tr(2, 10, first_seen="2026-13-01")), 400, "INVALID_FIELD")
    c.expect("first_seen=null", c.send(c.tr(2, 10, first_seen=None)), 200, decision="APPROVE")
    c.expect("first_seen='2026-01-15'", c.send(c.tr(3, 10, m=2, first_seen="2026-01-15")), 200, decision="APPROVE")


@case("VAL-10", "Validation", "REQ-EVT-008", "memo is optional: absent and null accepted, non-string -> INVALID_FIELD")
def _(c):
    c.start()
    c.err("memo=123", c.send(c.tr(2, 10, memo=123)), 400, "INVALID_FIELD")
    c.expect("memo absent", c.send(c.tr(2, 10)), 200, decision="APPROVE")
    e = c.tr(3, 10, m=2)
    e["memo"] = None
    c.expect("memo=null", c.send(e), 200, decision="APPROVE")


@case("VAL-11", "Validation", "REQ-VAL-003", "Wrong JSON types: success=\"true\", ref_seq=0/\"2\", customer as string, counterparty as list -> INVALID_FIELD")
def _(c):
    c.start()
    e = c.login(2)
    e["success"] = "true"
    c.err("success='true'", c.send(e), 400, "INVALID_FIELD")
    c.err("ref_seq=0", c.send(c.verdict(2, 0, "FRAUD")), 400, "INVALID_FIELD")
    c.err("ref_seq='2'", c.send(c.verdict(2, "2", "FRAUD")), 400, "INVALID_FIELD")
    c.err("customer='C-1'", c.send(c.tr(2, 10, cust="C-1")), 400, "INVALID_FIELD")
    e = c.tr(2, 10)
    e["counterparty"] = ["X-9"]
    c.err("counterparty=[...]", c.send(e), 400, "INVALID_FIELD")
    c.err("account_age_days=-1", c.send(c.tr(2, 10, cust=dict(CUST, account_age_days=-1))), 400, "INVALID_FIELD")
    c.err("avg_monthly_out='0'", c.send(c.tr(2, 10, cust=dict(CUST, avg_monthly_out="0"))), 400, "INVALID_FIELD")


@case("VAL-12", "Validation", "REQ-VAL-004", "Unknown event type (incl. wrong case) -> 400 UNKNOWN_TYPE")
def _(c):
    c.start()
    for t in ("WIRE", "transfer", "Transfer", ""):
        e = c.tr(2, 10)
        e["type"] = t
        c.err(f"type={t!r}", c.send(e), 400, "UNKNOWN_TYPE")


@case("VAL-13", "Validation", "REQ-VAL-005", "Event for a session with no SESSION_START -> 400 UNKNOWN_SESSION")
def _(c):
    c.err("TRANSFER, unknown session", c.send(c.tr(2, 10)), 400, "UNKNOWN_SESSION")
    c.err("LOGIN, unknown session", c.send(c.login(2)), 400, "UNKNOWN_SESSION")
    c.err("SESSION_END, unknown session", c.send(c.env(2, "SESSION_END")), 400, "UNKNOWN_SESSION")


@case("VAL-14", "Validation", "REQ-VAL-006", "Money event on an account not in config, or INTERNAL to an unknown account -> 400 UNKNOWN_ACCOUNT")
def _(c):
    c.start()
    c.err("TRANSFER from A-77", c.send(c.tr(2, 10, acct="A-77")), 400, "UNKNOWN_ACCOUNT")
    c.err("INTERNAL to A-99", c.send(c.tr(2, 10, payee="A-99", rail="INTERNAL")), 400, "UNKNOWN_ACCOUNT")
    c.err("CARD_TXN from A-77", c.send(c.card(2, 10, acct="A-77")), 400, "UNKNOWN_ACCOUNT")
    c.err("SALARY_CREDIT to A-77", c.send(c.salary(2, 10, acct="A-77")), 400, "UNKNOWN_ACCOUNT")


@case("VAL-15", "Validation", "REQ-VAL-006", "External payees are not checked: X- payee and A- payee on NPSB are accepted")
def _(c):
    c.start()
    c.expect("NPSB to X-123", c.send(c.tr(2, 10, payee="X-123")), 200, decision="APPROVE")
    c.expect("NPSB to A-999 (not INTERNAL)", c.send(c.tr(3, 10, m=2, payee="A-999")), 200, decision="APPROVE")


@case("VAL-16", "Validation", "REQ-EVT-007", "Unknown extra fields are ignored; Bangla/Banglish memo accepted")
def _(c):
    c.start()
    e = c.tr(2, 10, memo="ভাই টাকা পাঠাও bhai urgent")
    e["x_debug"] = {"a": [1, 2]}
    e["customer"] = dict(CUST, loyalty_tier="GOLD")
    c.expect("extra fields + Bangla memo", c.send(e), 200, decision="APPROVE", balance_after=99990)


@case("VAL-17", "Validation", "REQ-VAL-013", "A 400 changes no state and does not take its seq's turn")
def _(c):
    c.start()
    bad = c.tr(2, 10)
    bad["amount"] = -5
    c.err("invalid seq 2", c.send(bad), 400, "INVALID_FIELD")
    c.err("same invalid seq 2 again (not stored)", c.send(bad), 400, "INVALID_FIELD")
    r = c.send(c.tr(2, 500))
    c.expect("valid seq 2 afterwards", r, 200, decision="APPROVE", balance_after=99500)
    c.check("valid seq 2 answered without a gap wait (< 1 s)", r.dt < 1.0, "< 1.0 s", f"{r.dt:.2f} s")


@case("VAL-18", "Validation", "REQ-EVT-018", "avg_monthly_out = 0 and large (>32-bit) balances/amounts are valid")
def _(c):
    c.start(bal=10_000_000_000)
    r = c.send(c.tr(2, 5_000_000_000, cust=dict(CUST, avg_monthly_out=0)))
    c.expect("big amount, avg_monthly_out=0", r, 200, decision="APPROVE", balance_after=5_000_000_000)


# ================================================================ Session / ACK
@case("SES-01", "Session & ACK", "REQ-RESP-011", "Every non-money event gets exactly the ACK body")
def _(c):
    r = c.start()
    c.eq("SESSION_START body", ACK, {k: r.get(k) for k in ACK})
    evs = [
        c.login(2),
        c.env(3, "SIM_SWAP", 2, customer=CUST),
        c.env(4, "DEVICE_CHANGE", 3, customer=CUST, old_device_id="D-1", new_device_id="D-2"),
        c.env(5, "PASSWORD_RESET", 4, customer=CUST, device_id="D-2", method="SMS_OTP"),
        c.env(6, "BENEFICIARY_ADD", 5, customer=CUST, beneficiary={"account_id": "X-1", "bank": "B", "name": "N"}),
        c.update(7, [], m=6),
        c.verdict(8, 1, "LEGIT", m=7),
        c.env(9, "SESSION_END", 8),
    ]
    for ev in evs:
        r = c.send(ev)
        c.expect(ev["type"], r, 200, **ACK)
        c.check(f"{ev['type']}: no balance_after (or null)", r.get("balance_after") is None, None, r.get("balance_after"))


@case("SES-02", "Isolation", "REQ-SES-001", "Two nights with the same account ids keep separate balances")
def _(c):
    s2 = c.new_sid()
    c.start(bal=100000)
    c.start(bal=100000, sid=s2)
    c.expect("night A: 30000 out", c.send(c.tr(2, 30000)), 200, balance_after=70000)
    c.expect("night B: 10 out", c.send(c.tr(2, 10, sid=s2)), 200, balance_after=99990)
    c.expect("night A: 1 out", c.send(c.tr(3, 1, m=2)), 200, balance_after=69999)


@case("SES-03", "Isolation", "REQ-SES-006", "Same seq numbers in different nights never count as duplicates/mismatches")
def _(c):
    s2 = c.new_sid()
    c.start()
    c.start(sid=s2)
    c.expect("night A seq 2 amount 100", c.send(c.tr(2, 100)), 200, balance_after=99900)
    c.expect("night B seq 2 amount 200", c.send(c.tr(2, 200, sid=s2)), 200, balance_after=99800)


@case("SES-04", "Isolation", "REQ-SES-006", "Freeze, holds and fraud payees in one night do not leak into another")
def _(c):
    s2 = c.new_sid()
    c.start([rule("R1", "freeze_big")])
    c.start([rule("R1", "fraud_payee")], sid=s2)
    c.expect("night A freezes A-1", c.send(c.tr(2, 60000)), 200, decision="DECLINE")
    c.expect("night B: A-1 not frozen", c.send(c.tr(2, 10, sid=s2, payee="X-BAD")), 200, decision="APPROVE")
    c.send(c.verdict(3, 2, "FRAUD"))  # night A: FRAUD on a declined transfer to X-9
    r = c.send(c.tr(3, 10, m=3, sid=s2, payee="X-9"))
    c.expect("night B: X-9 not a fraudster", r, 200, decision="APPROVE")


@case("SES-05", "Session & ACK", "REQ-IDM-002", "SESSION_START re-sent identically -> same ACK; changed -> 409 PAYLOAD_MISMATCH")
def _(c):
    c.start()
    c.expect("identical re-send", c.start(expect=False), 200, **ACK)
    c.err("changed config", c.start(bal=5, expect=False), 409, "PAYLOAD_MISMATCH")
    c.expect("balance still 100000", c.send(c.tr(2, 10)), 200, balance_after=99990)


# ================================================================ Ordering =====
@case("ORD-01", "Out-of-order", "REQ-ORD-002", "Wave: seq 3 arrives 80 ms before seq 2 -> processed in seq order")
def _(c):
    c.start(bal=100000)
    r3, r2 = c.par([c.tr(3, 50000, m=2), c.tr(2, 70000)], stagger=0.08)
    c.expect("seq 2 (70000)", r2, 200, decision="APPROVE", balance_after=30000)
    c.expect("seq 3 (50000)", r3, 200, decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"], balance_after=30000)
    c.check("no gap-timeout wait (< 1 s)", max(r2.dt, r3.dt) < 1.0, "< 1.0 s", f"{max(r2.dt, r3.dt):.2f} s")


@case("ORD-02", "Out-of-order", "REQ-ORD-002", "Reverse wave 4,3,2 (30 ms stagger) -> balances follow seq order")
def _(c):
    c.start(bal=100000)
    r4, r3, r2 = c.par([c.tr(4, 3000, m=3), c.tr(3, 2000, m=2), c.tr(2, 1000)], stagger=0.03)
    c.eq("seq 2 balance_after", 99000, r2.get("balance_after"))
    c.eq("seq 3 balance_after", 97000, r3.get("balance_after"))
    c.eq("seq 4 balance_after", 94000, r4.get("balance_after"))


@case("ORD-03", "Out-of-order", "REQ-ORD-003 / REQ-VAL-008", "Lost seq: gap timeout (~1.5 s) then continue; late copy -> 409 STALE_SEQ, no money effect")
def _(c):
    c.start(bal=100000)
    r3 = c.send(c.tr(3, 100, m=2))
    c.expect("seq 3 after the gap", r3, 200, decision="APPROVE", balance_after=99900)
    c.check("waited about gap_timeout_ms (1.2–3.0 s)", 1.2 < r3.dt < 3.0, "1.2–3.0 s", f"{r3.dt:.2f} s")
    c.err("late seq 2", c.send(c.tr(2, 50000)), 409, "STALE_SEQ")
    c.err("late seq 2 again", c.send(c.tr(2, 50000)), 409, "STALE_SEQ")
    c.expect("seq 4: balance untouched by stale seq 2", c.send(c.tr(4, 100, m=3)), 200, balance_after=99800)


@case("ORD-04", "Out-of-order", "REQ-ORD-003", "Several events waiting behind one hole are all released after the timeout")
def _(c):
    c.start(bal=100000)
    r3, r4 = c.par([c.tr(3, 100, m=2), c.tr(4, 200, m=3)], stagger=0.05)
    c.eq("seq 3 balance_after", 99900, r3.get("balance_after"))
    c.eq("seq 4 balance_after", 99700, r4.get("balance_after"))
    c.check("both answered < 8 s", max(r3.dt, r4.dt) < TIMEOUT_LIMIT_S, "< 8 s", f"{max(r3.dt, r4.dt):.2f} s")
    c.err("late seq 2", c.send(c.tr(2, 1)), 409, "STALE_SEQ")


@case("ORD-05", "Out-of-order", "REQ-RUL-011", "RULES_UPDATE applies by seq, not arrival: seq 3 arrives before the seq 2 update")
def _(c):
    c.start([rule("R1", "always_decline")])
    r3, r2 = c.par([c.tr(3, 100, m=2), c.update(2, [])], stagger=0.08)
    c.expect("seq 2 RULES_UPDATE", r2, 200, **ACK)
    c.expect("seq 3 uses the new (empty) ruleset", r3, 200, decision="APPROVE", matched_rules=[])


# ================================================================ Idempotency ==
@case("IDM-01", "Idempotency", "REQ-IDM-002", "Exact duplicate -> byte-identical response, no second debit")
def _(c):
    c.start([rule("R1", "hold_big")])
    e = c.tr(2, 20000)
    r1, r2 = c.send(e), c.send(e)
    c.eq("duplicate raw bytes identical", r1.raw.decode(), r2.raw.decode())
    c.expect("next transfer: debited once", c.send(c.tr(3, 10, m=2)), 200, balance_after=79990)


@case("IDM-02", "Idempotency", "REQ-IDM-002", "Duplicate with a different received_at is still a duplicate", by_design="Spec doesn't define 'same payload'; we ignore received_at (it's the network receive time).")
def _(c):
    c.start()
    r1 = c.send(c.tr(2, 100))
    e = c.tr(2, 100)
    e["received_at"] = T(9)
    c.eq("same response", r1.body, c.send(e).body)


@case("IDM-03", "Idempotency", "REQ-VAL-007", "Same seq, different payload -> 409 PAYLOAD_MISMATCH, no state change")
def _(c):
    c.start()
    c.send(c.tr(2, 100))
    c.err("amount changed", c.send(c.tr(2, 101)), 409, "PAYLOAD_MISMATCH")
    c.err("payee changed", c.send(c.tr(2, 100, payee="X-OTHER")), 409, "PAYLOAD_MISMATCH")
    c.err("type changed", c.send(c.cashout(2, 100)), 409, "PAYLOAD_MISMATCH")
    c.expect("next transfer: balance untouched", c.send(c.tr(3, 100, m=2)), 200, balance_after=99800)


@case("IDM-04", "Idempotency", "REQ-IDM-002", "Duplicate after a RULES_UPDATE returns the original answer")
def _(c):
    c.start([rule("R1", "hold_big")])
    r1 = c.send(c.tr(2, 20000))
    c.expect("original", r1, 200, decision="HOLD")
    c.expect("RULES_UPDATE to empty", c.send(c.update(3, [], m=2)), 200, **ACK)
    c.eq("duplicate still HOLD, same bytes", r1.raw.decode(), c.send(c.tr(2, 20000)).raw.decode())


@case("IDM-05", "Idempotency", "REQ-IDM-006", "5 concurrent copies of one transfer -> identical answers, debited once")
def _(c):
    c.start(bal=10000)
    rs = c.par([c.tr(2, 6000)] * 5)
    c.check("all 5 answers identical", len({r.raw for r in rs}) == 1, "1 distinct body", f"{len({r.raw for r in rs})} distinct")
    c.eq("decision", "APPROVE", rs[0].get("decision"))
    c.expect("next transfer: balance 4000 - 1", c.send(c.tr(3, 1, m=2)), 200, balance_after=3999)


@case("IDM-06", "Idempotency", "REQ-IDM-001", "Duplicate of a seq that is still pending (waiting on a hole) gets the same answer")
def _(c):
    c.start()
    e3 = c.tr(3, 100, m=2)
    r_a, r_b, r2 = c.par([e3, e3, c.tr(2, 50)], stagger=0.05)
    c.eq("pending duplicate answers identical", r_a.raw.decode(), r_b.raw.decode())
    c.eq("seq 2 balance_after", 99950, r2.get("balance_after"))
    c.eq("seq 3 balance_after (debited once)", 99850, r_a.get("balance_after"))


@case("IDM-07", "Idempotency", "REQ-IDM-004", "Duplicates are not feature history")
def _(c):
    c.start([rule("R1", "out_count", priority=9)])
    e = c.tr(2, 10)
    for _ in range(3):
        c.send(e)
    r = c.send(c.tr(3, 10, m=2))
    c.eq("f.out_count_10m counts seq 2 once", 1, (r.get("facts") or {}).get("f.out_count_10m"))
    c.eq("decision", "APPROVE", r.get("decision"))


@case("IDM-08", "Idempotency", "REQ-IDM-002", "Duplicate of a money-in / non-money / verdict event returns the stored body")
def _(c):
    c.start([rule("R1", "hold_big")])
    s = c.salary(2, 1000)
    r1 = c.send(s)
    c.eq("SALARY_CREDIT dup", r1.raw.decode(), c.send(s).raw.decode())
    c.send(c.tr(3, 20000, m=2))
    v = c.verdict(4, 3, "FRAUD", m=3)
    c.eq("verdict dup body", c.send(v).body, c.send(v).body)
    c.expect("verdict applied once (released once)", c.send(c.tr(5, 1, m=4)), 200, balance_after=100999)


# ================================================================ Pipeline =====
@case("PIP-01", "Ledger", "REQ-PIPE-002", "Money in (SALARY_CREDIT, REMITTANCE_IN): credited, APPROVE [NONE], rules never run")
def _(c):
    c.start([rule("R1", "always_decline")], bal=1000)
    c.expect("SALARY_CREDIT", c.send(c.salary(2, 500)), 200, decision="APPROVE", reason_codes=["NONE"],
             matched_rules=[], actions=[], balance_after=1500)
    c.expect("REMITTANCE_IN", c.send(c.remit(3, 250, m=2)), 200, decision="APPROVE", reason_codes=["NONE"],
             matched_rules=[], actions=[], balance_after=1750)


@case("PIP-02", "Ledger", "REQ-PIPE-004", "Funds boundary: amount == balance approves (to 0); balance + 1 declines")
def _(c):
    c.start(bal=5000)
    c.expect("amount == balance", c.send(c.tr(2, 5000)), 200, decision="APPROVE", balance_after=0)
    c.expect("1 Taka on empty account", c.send(c.tr(3, 1, m=2)), 200, decision="DECLINE",
             reason_codes=["INSUFFICIENT_FUNDS"], matched_rules=[], actions=[], balance_after=0)


@case("PIP-03", "Ledger", "REQ-PIPE-009", "Insufficient funds stops before the rule engine: matched_rules [] and facts {}")
def _(c):
    c.start([rule("R1", "always_hold"), rule("R2", "out_count", priority=2)], bal=100)
    r = c.send(c.tr(2, 101))
    c.expect("101 from 100", r, 200, decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"], matched_rules=[],
             actions=[], balance_after=100)
    c.check("facts empty/omitted", not r.get("facts"), {}, r.get("facts"))


@case("PIP-04", "Ledger", "REQ-PIPE-014", "HOLD reserves funds: available balance excludes open holds")
def _(c):
    c.start([rule("R1", "hold_big")], bal=50000)
    c.expect("hold 20000", c.send(c.tr(2, 20000)), 200, decision="HOLD", balance_after=30000)
    c.expect("30001 > available", c.send(c.tr(3, 30001, m=2)), 200, decision="DECLINE",
             reason_codes=["INSUFFICIENT_FUNDS"], balance_after=30000)
    c.expect("5000 approves", c.send(c.tr(4, 5000, m=3)), 200, decision="APPROVE", balance_after=25000)


@case("PIP-05", "Ledger", "REQ-PIPE-014", "All four money-out types debit on APPROVE")
def _(c):
    c.start(bal=10000)
    c.expect("TRANSFER 1000", c.send(c.tr(2, 1000)), 200, decision="APPROVE", balance_after=9000)
    c.expect("MFS_CASHOUT 1000", c.send(c.cashout(3, 1000, m=2)), 200, decision="APPROVE", balance_after=8000)
    c.expect("CARD_TXN 1000", c.send(c.card(4, 1000, m=3)), 200, decision="APPROVE", balance_after=7000)
    c.expect("BILL_PAY 1000", c.send(c.bill(5, 1000, m=4)), 200, decision="APPROVE", balance_after=6000)


@case("PIP-06", "Ledger", "REQ-PIPE-016", "Approved INTERNAL transfer credits the receiver immediately")
def _(c):
    c.start(bal=50000, bal2=0)
    c.expect("A-1 -> A-2 5000", c.send(c.tr(2, 5000, payee="A-2", rail="INTERNAL")), 200, decision="APPROVE",
             balance_after=45000)
    c.expect("A-2 spends 5000", c.send(c.tr(3, 5000, m=2, acct="A-2", cust=CUST2)), 200, decision="APPROVE",
             balance_after=0)


@case("PIP-07", "Ledger", "REQ-PIPE-016", "Held INTERNAL transfer credits the receiver only after LEGIT")
def _(c):
    c.start([rule("R1", "hold_big")], bal=50000, bal2=0)
    c.expect("A-1 -> A-2 20000 held", c.send(c.tr(2, 20000, payee="A-2", rail="INTERNAL")), 200,
             decision="HOLD", balance_after=30000)
    c.expect("A-2 has nothing yet", c.send(c.tr(3, 1, m=2, acct="A-2", cust=CUST2)), 200,
             reason_codes=["INSUFFICIENT_FUNDS"], balance_after=0)
    c.expect("LEGIT", c.send(c.verdict(4, 2, "LEGIT", m=3)), 200, **ACK)
    c.expect("A-2 can spend 9999", c.send(c.tr(5, 9999, m=4, acct="A-2", cust=CUST2)), 200, decision="APPROVE",
             balance_after=10001)
    c.expect("A-1 stays debited", c.send(c.tr(6, 1, m=5)), 200, balance_after=29999)


@case("PIP-08", "Ledger", "REQ-PIPE-020", "Every money response carries an explanation string")
def _(c):
    c.start([rule("R1", "hold_big")], bal=30000)
    for label, ev in (("APPROVE", c.tr(2, 10)), ("HOLD", c.tr(3, 10000, m=2)),
                      ("DECLINE funds", c.tr(4, 999999, m=3)), ("money in", c.salary(5, 1, m=4))):
        r = c.send(ev)
        c.check(f"{label}: explanation present", isinstance(r.get("explanation"), str) and r.get("explanation"),
                "non-empty string", r.get("explanation"))


# ================================================================ Verdicts =====
@case("VER-01", "Ledger", "REQ-HOLD-005", "FRAUD on an open hold releases the reserved amount")
def _(c):
    c.start([rule("R1", "hold_big")], bal=50000)
    c.send(c.tr(2, 20000))
    c.expect("FRAUD", c.send(c.verdict(3, 2, "FRAUD")), 200, **ACK)
    c.expect("next transfer sees 50000", c.send(c.tr(4, 10, m=3)), 200, balance_after=49990)


@case("VER-02", "Ledger", "REQ-HOLD-005", "LEGIT on an open hold captures it (stays debited)")
def _(c):
    c.start([rule("R1", "hold_big")], bal=50000)
    c.send(c.tr(2, 20000))
    c.send(c.verdict(3, 2, "LEGIT"))
    c.expect("next transfer sees 30000", c.send(c.tr(4, 10, m=3)), 200, balance_after=29990)


@case("VER-03", "Ledger", "REQ-HOLD-006", "Verdict on an approved transfer, a non-money event, or a never-sent seq: no money effect")
def _(c):
    c.start(bal=50000)
    c.send(c.tr(2, 1000))
    c.expect("FRAUD on approved seq 2", c.send(c.verdict(3, 2, "FRAUD")), 200, **ACK)
    c.expect("LEGIT on SESSION_START", c.send(c.verdict(4, 1, "LEGIT", m=3)), 200, **ACK)
    c.expect("FRAUD on seq 99", c.send(c.verdict(5, 99, "FRAUD", m=4)), 200, **ACK)
    c.expect("balance unchanged", c.send(c.tr(6, 10, m=5)), 200, balance_after=48990)


@case("VER-04", "Ledger", "REQ-HOLD-006", "Repeated verdicts: FRAUD twice releases once; FRAUD after LEGIT does nothing")
def _(c):
    c.start([rule("R1", "hold_big")], bal=50000)
    c.send(c.tr(2, 20000))
    c.send(c.verdict(3, 2, "FRAUD"))
    c.send(c.verdict(4, 2, "FRAUD", m=3))
    c.expect("released once", c.send(c.tr(5, 10, m=4)), 200, balance_after=49990)
    c.send(c.tr(6, 10000, m=5))  # new hold -> 39990
    c.send(c.verdict(7, 6, "LEGIT", m=6))
    c.send(c.verdict(8, 6, "FRAUD", m=7))
    c.expect("LEGIT then FRAUD: stays captured", c.send(c.tr(9, 10, m=8)), 200, balance_after=39980)


@case("VER-05", "Ledger", "REQ-HOLD-006", "Verdict for a future seq has no effect when that event later arrives")
def _(c):
    c.start([rule("R1", "hold_big")], bal=50000)
    c.expect("FRAUD on future seq 3", c.send(c.verdict(2, 3, "FRAUD", m=1)), 200, **ACK)
    c.expect("seq 3 held", c.send(c.tr(3, 20000, m=2)), 200, decision="HOLD", balance_after=30000)
    c.expect("hold still open", c.send(c.tr(4, 10, m=3)), 200, balance_after=29990)


@case("VER-06", "Rule engine", "REQ-HOLD-007", "FRAUD on an APPROVED transfer still marks its payee as a confirmed fraudster")
def _(c):
    c.start([rule("R1", "fraud_payee", priority=5)])
    r = c.send(c.tr(2, 100, payee="X-BAD"))
    c.expect("first transfer", r, 200, decision="APPROVE")
    c.eq("facts.counterparty.confirmed_fraud before", False, (r.get("facts") or {}).get("counterparty.confirmed_fraud"))
    c.send(c.verdict(3, 2, "FRAUD"))
    r = c.send(c.tr(4, 100, m=3, payee="X-BAD"))
    c.expect("same payee after FRAUD", r, 200, decision="DECLINE", reason_codes=["MULE_ACTIVITY"], matched_rules=["R1"])
    c.eq("facts.counterparty.confirmed_fraud after", True, (r.get("facts") or {}).get("counterparty.confirmed_fraud"))
    c.expect("other payee unaffected", c.send(c.tr(5, 100, m=4, payee="X-OK")), 200, decision="APPROVE")


@case("VER-07", "Rule engine", "REQ-HOLD-007", "FRAUD on a DECLINED (insufficient funds) transfer also marks the payee")
def _(c):
    c.start([rule("R1", "fraud_payee", priority=5)], bal=1000)
    c.expect("declined for funds", c.send(c.tr(2, 5000, payee="X-Z")), 200, reason_codes=["INSUFFICIENT_FUNDS"])
    c.send(c.verdict(3, 2, "FRAUD"))
    c.expect("next transfer to X-Z", c.send(c.tr(4, 10, m=3, payee="X-Z")), 200, decision="DECLINE",
             matched_rules=["R1"])


# ================================================================ Hold capacity
@case("CAP-01", "Ledger", "REQ-PIPE-006", "Hour full: HOLD becomes APPROVE [HOLD_CAPACITY_EXCEEDED], matched_rules kept, amount debited")
def _(c):
    c.start([rule("R1", "hold_big")], cap=1, bal=100000)
    c.expect("1st hold", c.send(c.tr(2, 20000)), 200, decision="HOLD", balance_after=80000)
    c.expect("2nd in same hour", c.send(c.tr(3, 20000, m=30)), 200, decision="APPROVE",
             reason_codes=["HOLD_CAPACITY_EXCEEDED"], matched_rules=["R1"], actions=[], balance_after=60000)


@case("CAP-02", "Ledger", "REQ-HOLD-001", "Capacity is per Dhaka clock hour: 23:59:59 and 00:00:00 are different hours")
def _(c):
    c.start([rule("R1", "hold_big")], cap=1, bal=100000)
    c.expect("hold at 23:59:59", c.send(c.tr(2, 20000, m=59, s=59)), 200, decision="HOLD")
    c.expect("hold at 00:00:00", c.send(c.tr(3, 20000, m=60)), 200, decision="HOLD")
    c.expect("00:30 -> capacity used", c.send(c.tr(4, 20000, m=90)), 200, reason_codes=["HOLD_CAPACITY_EXCEEDED"])


@case("CAP-03", "Ledger", "REQ-HOLD-001", "hold_capacity_per_hour = 0: every HOLD becomes APPROVE")
def _(c):
    c.start([rule("R1", "hold_big")], cap=0, bal=100000)
    c.expect("first hold", c.send(c.tr(2, 20000)), 200, decision="APPROVE",
             reason_codes=["HOLD_CAPACITY_EXCEEDED"], matched_rules=["R1"], balance_after=80000)


@case("CAP-04", "Ledger", "REQ-HOLD-003", "Resolving a hold does not give capacity back in that hour")
def _(c):
    c.start([rule("R1", "hold_big")], cap=1, bal=100000)
    c.send(c.tr(2, 20000))
    c.send(c.verdict(3, 2, "FRAUD"))
    c.expect("next hold same hour", c.send(c.tr(4, 20000, m=5)), 200, decision="APPROVE",
             reason_codes=["HOLD_CAPACITY_EXCEEDED"])


@case("CAP-05", "Ledger", "REQ-HOLD-002", "Capacity-converted APPROVEs and HOLD defaults: only final HOLDs use capacity")
def _(c):
    c.start([], cap=2, bal=100000, default=("HOLD", "MULE_ACTIVITY"))
    c.expect("default HOLD #1", c.send(c.tr(2, 100)), 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"],
             matched_rules=[], balance_after=99900)
    c.expect("default HOLD #2", c.send(c.tr(3, 100, m=2)), 200, decision="HOLD")
    c.expect("#3 over capacity", c.send(c.tr(4, 100, m=3)), 200, decision="APPROVE",
             reason_codes=["HOLD_CAPACITY_EXCEEDED"], balance_after=99700)


# ================================================================ Freeze =======
@case("FRZ-01", "Ledger", "REQ-PIPE-007", "DECLINE with freeze -> one FREEZE action, balance unchanged")
def _(c):
    c.start([rule("R1", "freeze_big")], bal=100000)
    c.expect("60000", c.send(c.tr(2, 60000)), 200, decision="DECLINE", reason_codes=["MULE_ACTIVITY"],
             matched_rules=["R1"], actions=[{"type": "FREEZE", "account_id": "A-1"}], balance_after=100000)


@case("FRZ-02", "Ledger", "REQ-FRZ-001", "Frozen account: every later money-out -> DECLINE [ACCOUNT_FROZEN], before the funds check")
def _(c):
    c.start([rule("R1", "freeze_big")], bal=100000)
    c.send(c.tr(2, 60000))
    for label, ev in (("TRANSFER 5", c.tr(3, 5, m=2)), ("CARD_TXN 5", c.card(4, 5, m=3)),
                      ("amount > balance", c.tr(5, 999999, m=4))):
        r = c.send(ev)
        c.expect(label, r, 200, decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"], matched_rules=[], actions=[],
                 balance_after=100000)
        c.check(f"{label}: facts empty", not r.get("facts"), {}, r.get("facts"))


@case("FRZ-03", "Ledger", "REQ-FRZ-002", "Money in to a frozen account is still credited; other accounts unaffected")
def _(c):
    c.start([rule("R1", "freeze_big")], bal=100000, bal2=500)
    c.send(c.tr(2, 60000))
    c.expect("salary into frozen A-1", c.send(c.salary(3, 1000, m=2)), 200, decision="APPROVE",
             reason_codes=["NONE"], balance_after=101000)
    c.expect("A-1 still frozen", c.send(c.tr(4, 1, m=3)), 200, reason_codes=["ACCOUNT_FROZEN"])
    c.expect("A-2 not frozen", c.send(c.tr(5, 100, m=4, acct="A-2", cust=CUST2)), 200, decision="APPROVE",
             balance_after=400)


@case("FRZ-04", "Ledger", "REQ-RUL-009", "DECLINE without freeze -> actions [] and the account is not frozen")
def _(c):
    c.start([rule("R1", "always_decline")], bal=1000)
    c.expect("1st decline", c.send(c.tr(2, 10)), 200, decision="DECLINE", reason_codes=["MULE_ACTIVITY"], actions=[])
    c.expect("2nd decline is by rule, not ACCOUNT_FROZEN", c.send(c.tr(3, 10, m=2)), 200,
             reason_codes=["MULE_ACTIVITY"], matched_rules=["R1"])


# ================================================================ Rule engine ==
@case("RUL-01", "Rule engine", "REQ-RUL-006", "Lower priority evaluated first (matched_rules order)")
def _(c):
    c.start([rule("A", "always_decline", priority=2), rule("B", "always_hold", priority=1)])
    c.expect("both match", c.send(c.tr(2, 10)), 200, matched_rules=["B", "A"])


@case("RUL-02", "Rule engine", "REQ-RUL-006", "Equal priority: id in code-point order (\"B\" < \"R10\" < \"R9\" < \"a\")")
def _(c):
    c.start([rule(i, "always_hold", priority=3) for i in ("a", "R9", "R10", "B")])
    c.expect("order", c.send(c.tr(2, 10)), 200, matched_rules=["B", "R10", "R9", "a"])


@case("RUL-03", "Rule engine", "REQ-RUL-007 / REQ-RESP-007", "enabled:false rule is skipped and its facts are not echoed")
def _(c):
    c.start([rule("R1", "always_decline", enabled=False)])
    r = c.send(c.tr(2, 10))
    c.expect("disabled decline", r, 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[])
    c.check("facts has no txn.hour", "txn.hour" not in (r.get("facts") or {}), "no txn.hour", r.get("facts"))


@case("RUL-04", "Rule engine", "REQ-RUL-010", "Matching stop rule ends evaluation; a non-matching stop rule has no effect")
def _(c):
    c.start([rule("R1", "memo_missing_stop", priority=1), rule("R2", "always_decline", priority=2)])
    c.expect("memo absent -> R1 stops", c.send(c.tr(2, 10)), 200, decision="APPROVE", reason_codes=["NONE"],
             matched_rules=["R1"])
    c.expect("memo present -> R2 decides", c.send(c.tr(3, 10, m=2, memo="rent")), 200, decision="DECLINE",
             matched_rules=["R2"])


@case("RUL-05", "Rule engine", "REQ-RUL-043", "Several matches: most severe decision wins, NONE dropped from reasons",
      by_design="Spec leaves the combination open; we take the most severe (DECLINE > HOLD > APPROVE).")
def _(c):
    c.start([rule("R1", "always_hold", priority=1), rule("R2", "approve_not_small_home", priority=2)])
    c.expect("HOLD + APPROVE", c.send(c.tr(2, 5000)), 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"],
             matched_rules=["R1", "R2"])


@case("RUL-06", "Rule engine", "REQ-RUL-044", "Reasons: evaluation order, de-duplicated",
      by_design="Spec says order matters but not whether codes repeat; we de-duplicate.")
def _(c):
    c.start([rule("R1", "always_decline", priority=1), rule("R2", "always_hold", priority=2),
             rule("R3", "not_home", priority=0)])
    r = c.send(c.tr(2, 10, geo="Chattogram"))
    c.expect("3 matches", r, 200, decision="DECLINE", reason_codes=["ACCOUNT_TAKEOVER", "MULE_ACTIVITY"],
             matched_rules=["R3", "R1", "R2"], actions=[])
    c.eq("facts", {"txn.geo_is_home": False, "txn.hour": 23}, r.get("facts"))


@case("RUL-07", "Rule engine", "REQ-RESP-003", "Only an APPROVE/NONE rule matched -> reason_codes [\"NONE\"]")
def _(c):
    c.start([rule("R1", "approve_not_small_home")])
    c.expect("APPROVE NONE", c.send(c.tr(2, 5000)), 200, decision="APPROVE", reason_codes=["NONE"],
             matched_rules=["R1"])


@case("RUL-08", "Rule engine", "REQ-RUL-008", "No match -> ruleset default, including a non-APPROVE default")
def _(c):
    s2 = c.new_sid()
    c.start([], default=("DECLINE", "MULE_ACTIVITY"))
    c.expect("default DECLINE", c.send(c.tr(2, 10)), 200, decision="DECLINE", reason_codes=["MULE_ACTIVITY"],
             matched_rules=[], actions=[], balance_after=100000)
    c.start([rule("R1", "empty_in")], sid=s2, default=("HOLD", "ACCOUNT_TAKEOVER"))
    c.expect("default HOLD", c.send(c.tr(2, 10, sid=s2)), 200, decision="HOLD",
             reason_codes=["ACCOUNT_TAKEOVER"], matched_rules=[], balance_after=99990)


@case("RUL-09", "Rule engine", "REQ-RUL-001", "RULES_UPDATE fully replaces the ruleset (rules and default)")
def _(c):
    c.start([rule("R1", "always_decline")])
    c.expect("before", c.send(c.tr(2, 10)), 200, decision="DECLINE")
    c.expect("RULES_UPDATE", c.send(c.update(3, [rule("N1", "hold_big")], m=2)), 200, **ACK)
    c.expect("after, small amount", c.send(c.tr(4, 10, m=3)), 200, decision="APPROVE", matched_rules=[])
    c.expect("after, big amount", c.send(c.tr(5, 20000, m=4)), 200, decision="HOLD", matched_rules=["N1"])


@case("RUL-10", "Rule engine", "REQ-RUL-025 / REQ-RUL-026", "Strict types: amount vs the string \"7000\", is_new vs the number 1 never match")
def _(c):
    c.start([rule("R1", "amount_str"), rule("R2", "is_new_num")])
    c.expect("amount 7000, new payee", c.send(c.tr(2, 7000)), 200, decision="APPROVE", matched_rules=[])


@case("RUL-11", "Rule engine", "REQ-RUL-020", "Empty 'one of' list is never true")
def _(c):
    c.start([rule("R1", "empty_in")])
    c.expect("no match", c.send(c.tr(2, 10)), 200, decision="APPROVE", matched_rules=[])


@case("RUL-12", "Rule engine", "REQ-VAL-009 / REQ-API-008", "Uncompilable rule text: dropped, the rest of the ruleset still applies",
      by_design="Spec allows 422 COMPILATION_FAILED; we drop only the bad rule and ACK, so one bad sentence can't wipe the ruleset (AGENTS.md invariant 5).")
def _(c):
    r = c.start([rule("R1", "gibberish"), rule("R2", "hold_big", priority=2)], expect=False)
    c.expect("SESSION_START", r, 200, **ACK)
    c.expect("R2 still live", c.send(c.tr(2, 20000)), 200, decision="HOLD", matched_rules=["R2"])
    c.expect("RULES_UPDATE with only gibberish", c.send(c.update(3, [rule("G", "gibberish")], m=2)), 200, **ACK)
    c.expect("falls to default", c.send(c.tr(4, 20000, m=3)), 200, decision="APPROVE", matched_rules=[])


# ================================================================ Facts ========
@case("FAC-01", "Facts", "REQ-FACT-009 / REQ-RESP-008", "Undefined thing (risk score) reads as missing: leaf false, never computed")
def _(c):
    c.start([rule("R1", "risk_score")])
    r = c.send(c.tr(2, 10))
    c.expect("risk score rule", r, 200, decision="APPROVE", matched_rules=[])
    vals = [v for v in (r.get("facts") or {}).values() if v is not None]
    c.check("no non-null value invented for it", not vals, "all null / absent", r.get("facts"))


@case("FAC-02", "Facts", "REQ-FACT-011", "Count with no history is 0, not null")
def _(c):
    c.start([rule("R1", "out_count", priority=9)])
    r = c.send(c.tr(2, 10))
    c.eq("f.out_count_10m", 0, (r.get("facts") or {}).get("f.out_count_10m", "<absent>"))


@case("FAC-03", "Facts", "REQ-FACT-008", "Window [t-10m, t] includes both ends; 10:01 earlier is outside")
def _(c):
    c.start([rule("R1", "out_count", priority=9)])
    c.send(c.tr(2, 10, m=0))
    r = c.send(c.tr(3, 10, m=10))
    c.eq("event exactly 10 min earlier counts", 1, (r.get("facts") or {}).get("f.out_count_10m"))
    r = c.send(c.tr(4, 10, m=20, s=1))
    c.eq("events 10:01 and 20:01 earlier excluded", 0, (r.get("facts") or {}).get("f.out_count_10m"))


@case("FAC-04", "Facts", "REQ-FACT-005", "History counts every processed event whatever its decision (declined too), across all four out types")
def _(c):
    c.start([rule("R1", "out_count", priority=9)], bal=1000)
    c.send(c.tr(2, 999999))          # declined: insufficient funds
    c.send(c.card(3, 10, m=2))
    c.send(c.bill(4, 10, m=3))
    r = c.send(c.cashout(5, 10, m=4))
    c.eq("f.out_count_10m", 3, (r.get("facts") or {}).get("f.out_count_10m"))
    c.expect("count >= 2 -> HOLD", r, 200, decision="HOLD", reason_codes=["ACCOUNT_TAKEOVER"])


@case("FAC-05", "Facts", "REQ-FACT-005", "Invalid (400) and given-up events are not history")
def _(c):
    c.start([rule("R1", "out_count", priority=9)])
    bad = c.tr(2, 10)
    bad["rail"] = "SWIFT"
    c.send(bad)                                     # 400, not history
    c.send(c.tr(3, 10, m=2))                        # seq 2 never arrives validly -> given up
    r = c.send(c.tr(4, 10, m=3))
    c.eq("f.out_count_10m (only seq 3)", 1, (r.get("facts") or {}).get("f.out_count_10m"))


@case("FAC-06", "Facts", "REQ-FACT-003", "account.balance is the available balance before this event; txn.hour is the Dhaka hour")
def _(c):
    c.start([rule("R1", "low_balance"), rule("R2", "always_decline", enabled=False)], bal=4000)
    r = c.send(c.tr(2, 100))
    c.expect("balance 4000 < 5000", r, 200, decision="HOLD", reason_codes=["NONE"], matched_rules=["R1"],
             balance_after=3900)
    c.eq("facts", {"account.balance": 4000}, r.get("facts"))


@case("FAC-07", "Facts", "REQ-FACT-003 / REQ-RUL-024", "txn.geo_is_home on an event without geo (CARD_TXN) is missing -> null",
      by_design="Spec: the fact exists only on events that carry a geo.")
def _(c):
    c.start([rule("R1", "not_home")])
    r = c.send(c.card(2, 10))
    c.expect("card payment", r, 200, decision="APPROVE", matched_rules=[])
    c.eq("facts", {"txn.geo_is_home": None}, r.get("facts"))
    r = c.send(c.tr(3, 10, m=2, geo="Sylhet"))
    c.expect("transfer outside home", r, 200, decision="HOLD", matched_rules=["R1"])
    c.eq("facts", {"txn.geo_is_home": False}, r.get("facts"))


@case("FAC-08", "Facts", "REQ-FACT-002", "counterparty.first_seen_days: null first_seen is missing (no match); 1 day ago matches")
def _(c):
    c.start([rule("R1", "first_seen")])
    r = c.send(c.tr(2, 10, first_seen=None))
    c.expect("first_seen null", r, 200, decision="APPROVE", matched_rules=[])
    c.eq("facts", {"counterparty.first_seen_days": None}, r.get("facts"))
    r = c.send(c.tr(3, 10, m=2, first_seen="2026-12-09"))
    c.expect("first_seen yesterday", r, 200, decision="HOLD", matched_rules=["R1"])
    c.eq("facts", {"counterparty.first_seen_days": 1}, r.get("facts"))


# ================================================================ Concurrency ==
@case("CON-01", "Concurrency", "REQ-SES-005 / REQ-ORD-006", "Rush hour: 30 parallel shuffled transfers of 1000 from 10000 -> exactly 10 approved, never overdrawn")
def _(c):
    import random
    c.start(bal=10000)
    evs = [c.tr(i + 2, 1000, m=1, s=i) for i in range(30)]
    shuffled = evs[:]
    random.shuffle(shuffled)
    rs = c.par(shuffled)
    by_seq = {ev["seq"]: r for ev, r in zip(shuffled, rs)}
    decisions = [by_seq[s].get("decision") for s in range(2, 32)]
    c.eq("first 10 seqs APPROVE, rest DECLINE", ["APPROVE"] * 10 + ["DECLINE"] * 20, decisions)
    c.eq("last balance_after", 0, by_seq[31].get("balance_after"))
    neg = [r.get("balance_after") for r in rs if (r.get("balance_after") or 0) < 0]
    c.check("no negative balance", not neg, [], neg)
    c.check("all answered < 8 s", max(r.dt for r in rs) < TIMEOUT_LIMIT_S, "< 8 s", f"{max(r.dt for r in rs):.2f} s")


@case("CON-02", "Concurrency", "REQ-SES-005", "10 nights in parallel, 5 transfers each -> every night's ledger correct")
def _(c):
    sids = [c.new_sid() for _ in range(10)]
    for k, s in enumerate(sids):
        c.start(bal=10000 * (k + 1), sid=s)
    evs = [c.tr(i + 2, 100 * (k + 1), m=1, s=i, sid=s) for k, s in enumerate(sids) for i in range(5)]
    rs = c.par(evs)
    for k, s in enumerate(sids):
        last = [r for ev, r in zip(evs, rs) if ev["session_id"] == s and ev["seq"] == 6][0]
        c.eq(f"night {k}: final balance", 10000 * (k + 1) - 5 * 100 * (k + 1), last.get("balance_after"))


@case("CON-03", "Concurrency", "REQ-PIPE-013", "Parallel INTERNAL transfers both ways conserve total money")
def _(c):
    c.start(bal=50000, bal2=50000)
    evs = []
    for i in range(20):
        if i % 2 == 0:
            evs.append(c.tr(i + 2, 1000 + i, m=1, s=i, payee="A-2", rail="INTERNAL"))
        else:
            evs.append(c.tr(i + 2, 700 + i, m=1, s=i, payee="A-1", rail="INTERNAL", acct="A-2", cust=CUST2))
    rs = c.par(evs)
    c.check("all approved", all(r.get("decision") == "APPROVE" for r in rs), "20 x APPROVE",
            [r.get("decision") for r in rs])
    a1 = c.send(c.salary(22, 1, m=2)).get("balance_after")
    a2 = c.send(c.salary(23, 1, m=2, s=1, acct="A-2", cust=CUST2)).get("balance_after")
    c.eq("A-1 + A-2 after +1 each", 100002, (a1 or 0) + (a2 or 0))


# ================================================================ runner =======
def run_case(base, cs):
    c = Ctx(base)
    t = time.perf_counter()
    try:
        cs["fn"](c)
    except Exception:
        c.check("case raised no exception", False, "no exception", traceback.format_exc(limit=3))
    dur = time.perf_counter() - t
    lat = max((r.dt for _, r in c.requests), default=0.0)
    slow = [d for d, r in c.requests if r.dt >= TIMEOUT_LIMIT_S]
    if slow:
        c.check("every request < 8 s", False, "< 8 s", slow)
    if not c.checks:
        c.check("case made at least one check", False, ">= 1 check", 0)
    ok = all(x[1] for x in c.checks)
    return {**cs, "ok": ok, "checks": c.checks, "requests": c.requests, "max_lat": lat, "dur": dur,
            "n_req": len(c.requests)}


def run_all(base, workers=8):
    results = [None] * len(CASES)
    idx = iter(range(len(CASES)))
    lock = threading.Lock()

    def worker():
        while True:
            with lock:
                i = next(idx, None)
            if i is None:
                return
            results[i] = run_case(base, CASES[i])
            r = results[i]
            print(f"{'PASS' if r['ok'] else 'FAIL'}  {r['id']:7} {r['title'][:80]}", flush=True)
    ths = [threading.Thread(target=worker) for _ in range(workers)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    return results


def _cell(v, n=90):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = s.replace("|", "\\|").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def report(base, results, wall):
    now = datetime.now(BD).strftime("%Y-%m-%d %H:%M:%S +06:00")
    n_ok = sum(r["ok"] for r in results)
    n_chk = sum(len(r["checks"]) for r in results)
    n_chk_ok = sum(sum(1 for x in r["checks"] if x[1]) for r in results)
    lats = sorted(rq.dt for r in results for _, rq in r["requests"])

    def pct(p):
        return lats[min(len(lats) - 1, int(p * len(lats)))] * 1000 if lats else 0

    L = []
    L.append("# Night Watch: edge-case test report\n")
    L.append("Generated by `python tests/edge_cases.py` against a live server. Every case runs in its own "
             "fresh `session_id` and is compared with the expected answer from the official spec "
             "(requirement ids refer to [docs/OFFICIAL_REQUIREMENTS.md](docs/OFFICIAL_REQUIREMENTS.md)).\n")
    L.append("| | |\n|---|---|")
    L.append(f"| Target | `{base}` |")
    L.append(f"| Run at | {now} |")
    L.append(f"| Cases | **{n_ok}/{len(results)} passed** |")
    L.append(f"| Checks | {n_chk_ok}/{n_chk} passed |")
    L.append(f"| Requests | {len(lats)} (p50 {pct(.5):.0f} ms, p95 {pct(.95):.0f} ms, max {pct(1):.0f} ms; "
             f"the gap-timeout cases wait ~1500 ms on purpose) |")
    L.append(f"| Over 8 s | {sum(1 for x in lats if x >= TIMEOUT_LIMIT_S)} |")
    L.append(f"| Wall time | {wall:.1f} s |\n")
    L.append("Re-run: start the server (`uvicorn app.server:app --port 8000`), then "
             "`python tests/edge_cases.py http://127.0.0.1:8000` (or the deployed HTTPS URL).\n")

    L.append("## Summary by area\n")
    L.append("| Area | Cases | Passed | Failed |\n|---|---:|---:|---:|")
    dims = []
    for r in results:
        if r["dim"] not in dims:
            dims.append(r["dim"])
    for d in dims:
        rs = [r for r in results if r["dim"] == d]
        p = sum(r["ok"] for r in rs)
        L.append(f"| {d} | {len(rs)} | {p} | {len(rs) - p} |")
    L.append(f"| **Total** | **{len(results)}** | **{n_ok}** | **{len(results) - n_ok}** |\n")

    L.append("## All cases\n")
    for d in dims:
        L.append(f"### {d}\n")
        L.append("| ID | Requirement | Scenario | Checks | Result | Max latency |\n|---|---|---|---:|:---:|---:|")
        for r in (r for r in results if r["dim"] == d):
            n = len(r["checks"])
            p = sum(1 for x in r["checks"] if x[1])
            mark = "✅ PASS" if r["ok"] else "❌ FAIL"
            note = " *(by design)*" if r["by_design"] else ""
            L.append(f"| {r['id']} | {r['req']} | {_cell(r['title'], 200)}{note} | {p}/{n} | {mark} | "
                     f"{r['max_lat'] * 1000:.0f} ms |")
        L.append("")

    L.append("## Check details\n")
    L.append("Every assertion made, expected vs actual.\n")
    for r in results:
        L.append(f"<details><summary><b>{r['id']}</b> {'✅' if r['ok'] else '❌'} {_cell(r['title'], 200)}</summary>\n")
        L.append("| Check | Expected | Actual | |\n|---|---|---|:---:|")
        for label, ok, exp, act in r["checks"]:
            L.append(f"| {_cell(label, 80)} | `{_cell(exp)}` | `{_cell(act)}` | {'✅' if ok else '❌'} |")
        L.append("\n</details>\n")

    fails = [r for r in results if not r["ok"]]
    L.append("## Failures\n")
    if not fails:
        L.append("None. Every case matched the spec.\n")
    for r in fails:
        L.append(f"### {r['id']}: {r['title']}\n")
        L.append(f"Requirement: {r['req']}\n")
        for label, ok, exp, act in r["checks"]:
            if not ok:
                L.append(f"- **{label}**\n  - expected: `{_cell(exp, 400)}`\n  - actual: `{_cell(act, 400)}`")
        L.append("\nRequests in this case:\n\n```")
        for desc, rq in r["requests"]:
            L.append(f"{desc}  ->  {rq.short()}  ({rq.dt * 1000:.0f} ms)")
        L.append("```\n")

    L.append("## By-design deviations\n")
    L.append("These cases test choices where the spec is silent or allows more than one answer. "
             "They assert the project's documented behaviour (see docs/IMPLEMENTATION_PLAN.md §6), so a pass "
             "means \"works as designed\", not \"confirmed by the grader\".\n")
    L.append("| ID | Behaviour | Why |\n|---|---|---|")
    for r in results:
        if r["by_design"]:
            L.append(f"| {r['id']} | {_cell(r['title'], 200)} | {_cell(r['by_design'], 300)} |")
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("base", nargs="?", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default="docs/reports/EDGE_CASE_REPORT.md")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    base = a.base.rstrip("/")
    h = http(base, "GET", "/health")
    if h.status != 200:
        print(f"server not healthy at {base}: {h.short()}")
        return 2
    t = time.perf_counter()
    results = run_all(base, a.workers)
    wall = time.perf_counter() - t
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(report(base, results, wall))
    n_ok = sum(r["ok"] for r in results)
    print(f"\n{n_ok}/{len(results)} cases passed -> {a.out} ({wall:.1f} s)")
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
