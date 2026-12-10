"""Black-box edge cases for the Night Watch rule engine.

Every expected status/decision/balance/fact below is hand-computed from the
problem statement, not read from ``app/``.  The module is driven by
``run_demo.py``.

Scenario map
------------
health             health endpoint
validation         400 matrix + proof a 400 never takes a seq turn
ordering           a concurrent out-of-order wave is processed in seq order
duplicates         byte-identical duplicate reply, PAYLOAD_MISMATCH, dup-in-flight
gap_stale          gap timeout gives up a seq, late copy is STALE_SEQ, recovery
rules_update       live rules replacement, old replies stay frozen, disabled rule
hold_capacity      per-hour hold capacity converts extra holds to APPROVE
freeze             freeze applies to later debits but not credits
holds_verdicts     HOLD/FRAUD refund, LEGIT credit for INTERNAL, confirmed-fraud
session_isolation  two sessions never share balance/rules state
feature_probe      all 49 features + 8 built-ins in one response
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import (  # noqa: E402
    ACK,
    C2,
    Checker,
    Client,
    account,
    approve,
    beneficiary_add,
    bill_pay,
    card_txn,
    decline,
    device_change,
    event,
    freeze_action,
    hold,
    login,
    mfs_cashout,
    new_sid,
    password_reset,
    remittance,
    rule,
    rules_update,
    salary,
    session_end,
    sim_swap,
    start,
    transfer,
    ts,
    verdict,
)
from probe_rules import probe_rules  # noqa: E402


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _send(chk: Checker, c: Client, name: str, ev: dict, status: int, want: dict | None = None,
          *, exact: bool = False):
    r = c.post_event(ev)
    chk.response(name, r, status, want, exact=exact)
    return r


def _invalid(chk: Checker, c: Client, name: str, ev: dict, code: str) -> None:
    _send(chk, c, name, ev, 400, {"error": code})


# ---------------------------------------------------------------------------
# health
# ---------------------------------------------------------------------------
def health(c: Client, chk: Checker) -> None:
    r = c.get("/health")
    chk.response("health", r, 200, {"status": "ok"}, exact=True)


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------
def validation(c: Client, chk: Checker) -> None:
    s = new_sid("VAL")
    accounts = [account("A-1", "C-1", 100000), account("A-2", "C-2", 0)]
    _send(chk, c, "start", start(s, accounts, []), 200, ACK, exact=True)

    # Body-level failures.
    chk.response("raw malformed", c.post_raw(b"{"), 400, {"error": "MALFORMED_JSON"})
    chk.response("raw array", c.post_raw(b"[]"), 400, {"error": "MALFORMED_JSON"})
    chk.response("raw empty", c.post_raw(b""), 400, {"error": "MALFORMED_JSON"})

    base = login(s, 2, 1)

    def bad(name: str, mutate, code: str = "INVALID_FIELD") -> None:
        ev = copy.deepcopy(base)
        mutate(ev)
        _invalid(chk, c, name, ev, code)

    # envelope
    bad("missing session_id", lambda e: e.pop("session_id"), "MISSING_FIELD")
    bad("missing seq", lambda e: e.pop("seq"), "MISSING_FIELD")
    bad("seq zero", lambda e: e.__setitem__("seq", 0))
    bad("seq float", lambda e: e.__setitem__("seq", 1.5))
    bad("seq bool", lambda e: e.__setitem__("seq", True))
    bad("seq string", lambda e: e.__setitem__("seq", "2"))
    bad("missing type", lambda e: e.pop("type"), "MISSING_FIELD")
    bad("type int", lambda e: e.__setitem__("type", 5))
    bad("unknown type", lambda e: e.__setitem__("type", "NOPE"), "UNKNOWN_TYPE")
    bad("missing ts", lambda e: e.pop("ts"), "MISSING_FIELD")
    bad("bad ts", lambda e: e.__setitem__("ts", "2026-12-10T23:00:00"))
    bad("missing received_at", lambda e: e.pop("received_at"), "MISSING_FIELD")
    bad("bad received_at", lambda e: e.__setitem__("received_at", "yesterday"))

    # customer
    bad("missing customer", lambda e: e.pop("customer"), "MISSING_FIELD")
    bad("customer not object", lambda e: e.__setitem__("customer", "C-1"))
    bad("bad segment", lambda e: e["customer"].__setitem__("segment", "VIP"))
    bad("bad age_band", lambda e: e["customer"].__setitem__("age_band", "0-5"))
    bad("negative account age", lambda e: e["customer"].__setitem__("account_age_days", -1))
    bad("float avg monthly", lambda e: e["customer"].__setitem__("avg_monthly_out", 1.5))

    # login-specific
    bad("missing device", lambda e: e.pop("device_id"), "MISSING_FIELD")
    bad("device not string", lambda e: e.__setitem__("device_id", 5))
    bad("missing geo", lambda e: e.pop("geo"), "MISSING_FIELD")
    bad("missing success", lambda e: e.pop("success"), "MISSING_FIELD")
    bad("success int", lambda e: e.__setitem__("success", 1))

    # unknown session / account are server-side checks
    _invalid(chk, c, "unknown session", login(new_sid("NONE"), 2, 1), "UNKNOWN_SESSION")
    _invalid(chk, c, "unknown account", transfer(s, 2, 1000, 1, account="A-999"), "UNKNOWN_ACCOUNT")
    _invalid(
        chk,
        c,
        "unknown internal payee",
        transfer(s, 2, 1000, 1, payee="A-999", rail="INTERNAL"),
        "UNKNOWN_ACCOUNT",
    )

    # transfer-specific
    bad("missing account", lambda e: e.pop("account_id"), "MISSING_FIELD")
    for amount in (0, -5, 1.5, "100", True):
        bad(f"amount {amount!r}", lambda e, a=amount: e.__setitem__("amount", a))
    bad("missing rail", lambda e: e.pop("rail"), "MISSING_FIELD")
    bad("bad rail", lambda e: e.__setitem__("rail", "SWIFT"))
    bad("missing counterparty", lambda e: e.pop("counterparty"), "MISSING_FIELD")
    bad("counterparty not object", lambda e: e.__setitem__("counterparty", "X-1"))
    bad("missing payee account", lambda e: e["counterparty"].pop("account_id"), "MISSING_FIELD")
    bad("missing payee bank", lambda e: e["counterparty"].pop("bank"), "MISSING_FIELD")
    bad("missing payee name", lambda e: e["counterparty"].pop("name"), "MISSING_FIELD")
    bad("missing first_seen", lambda e: e["counterparty"].pop("first_seen"), "MISSING_FIELD")
    bad("bad first_seen", lambda e: e["counterparty"].__setitem__("first_seen", "10-12-2026"))
    bad("memo not string", lambda e: e.__setitem__("memo", 123))

    # other event types
    m = mfs_cashout(s, 2, 1000, 1)
    m.pop("agent_id")
    _invalid(chk, c, "mfs missing agent", m, "MISSING_FIELD")

    ct = card_txn(s, 2, 1000, 1)
    ct["merchant"].pop("country")
    _invalid(chk, c, "card missing merchant.country", ct, "MISSING_FIELD")

    ct = card_txn(s, 2, 1000, 1)
    ct["entry_mode"] = "TAP"
    _invalid(chk, c, "card bad entry_mode", ct, "INVALID_FIELD")

    b = bill_pay(s, 2, 1000, 1)
    b.pop("biller_category")
    _invalid(chk, c, "bill missing category", b, "MISSING_FIELD")

    sal = salary(s, 2, 1000, 1)
    sal.pop("source")
    _invalid(chk, c, "salary missing source", sal, "MISSING_FIELD")

    rem = remittance(s, 2, 1000, 1)
    rem.pop("source_country")
    _invalid(chk, c, "remittance missing country", rem, "MISSING_FIELD")

    ben = beneficiary_add(s, 2, 1)
    ben["beneficiary"].pop("name")
    _invalid(chk, c, "beneficiary missing name", ben, "MISSING_FIELD")

    dc = device_change(s, 2, 1)
    dc.pop("old_device_id")
    _invalid(chk, c, "device change missing old", dc, "MISSING_FIELD")

    pr = password_reset(s, 2, 1)
    pr.pop("method")
    _invalid(chk, c, "password reset missing method", pr, "MISSING_FIELD")

    ss = sim_swap(s, 2, 1)
    ss.pop("customer")
    _invalid(chk, c, "sim swap missing customer", ss, "MISSING_FIELD")

    v = verdict(s, 2, 1, "LEGIT", 1)
    v.pop("verdict")
    _invalid(chk, c, "missing verdict", v, "MISSING_FIELD")
    _invalid(chk, c, "bad verdict", verdict(s, 2, 1, "MAYBE", 1), "INVALID_FIELD")
    _invalid(chk, c, "bad ref_seq", verdict(s, 2, 0, "FRAUD", 1), "INVALID_FIELD")

    ru = rules_update(s, 2, {"rules": []}, 1)
    ru["rules"] = {"rules": "nope"}
    _invalid(chk, c, "rules not list", ru, "INVALID_FIELD")

    # config-level failures on a brand new session
    cfg_sid = new_sid("CFG")
    no_cfg = start(cfg_sid, accounts, [])
    no_cfg.pop("config")
    _invalid(chk, c, "start missing config", no_cfg, "MISSING_FIELD")

    bad_cfg = start(new_sid("CFG"), accounts, [])
    bad_cfg["config"]["accounts"] = "A-1"
    _invalid(chk, c, "start accounts not list", bad_cfg, "INVALID_FIELD")

    bad_cfg = start(new_sid("CFG"), accounts, [])
    bad_cfg["config"]["night_start"] = "2026-12-10 23:00:00"
    _invalid(chk, c, "start bad night_start", bad_cfg, "INVALID_FIELD")

    bad_cfg = start(new_sid("CFG"), accounts, [])
    bad_cfg["config"]["hold_capacity_per_hour"] = -1
    _invalid(chk, c, "start negative capacity", bad_cfg, "INVALID_FIELD")

    bad_cfg = start(new_sid("CFG"), accounts, [])
    bad_cfg["config"]["rules"] = {"rules": "nope"}
    _invalid(chk, c, "start rules not list", bad_cfg, "INVALID_FIELD")

    # All those 400s must not have consumed seq 2.
    _send(chk, c, "valid seq 2 after 400s", login(s, 2, 1), 200, ACK, exact=True)
    _send(chk, c, "session end", session_end(s, 3, 2), 200, ACK, exact=True)


# ---------------------------------------------------------------------------
# ordering
# ---------------------------------------------------------------------------
def ordering(c: Client, chk: Checker) -> None:
    s = new_sid("ORD")
    rsim = rule(
        "R-SIM",
        "If the customer has failed to log in 2 or more times in the 45 minutes before this event, "
        "and their SIM was swapped 60 minutes ago or less, decline it as an account takeover, "
        "freeze the account, and don't check any further rules.",
    )
    _send(chk, c, "start", start(s, [account("A-1", "C-1", 100000)], [rsim]), 200, ACK, exact=True)

    events = [
        ("login-2", login(s, 2, 1, success=False)),
        ("login-3", login(s, 3, 2, success=False)),
        ("sim-4", sim_swap(s, 4, 3)),
        ("transfer-5", transfer(s, 5, 1000, 4)),
    ]
    # Seq 5 arrives first and must wait for 2..4 instead of being processed eagerly.
    sent = [events[3], events[2], events[0], events[1]]
    responses = c.post_many([ev for _, ev in sent], stagger=0.02)
    by_seq = {ev["seq"]: r for (_, ev), r in zip(sent, responses)}

    chk.response("seq 2", by_seq[2], 200, ACK, exact=True)
    chk.response("seq 3", by_seq[3], 200, ACK, exact=True)
    chk.response("seq 4", by_seq[4], 200, ACK, exact=True)
    want = decline(
        100000,
        ["ACCOUNT_TAKEOVER"],
        ["R-SIM"],
        facts={"f.failed_logins_45m": 2, "f.mins_since_sim_swap": 1},
        actions=[freeze_action("A-1")],
    )
    chk.response("seq 5 ordered", by_seq[5], 200, want)


# ---------------------------------------------------------------------------
# duplicates
# ---------------------------------------------------------------------------
def duplicates(c: Client, chk: Checker) -> None:
    s = new_sid("DUP")
    rbig = rule(
        "R-BIG",
        "If the amount is 60000 Taka or more, decline it as mule activity and keep checking the rest.",
    )
    _send(chk, c, "start", start(s, [account("A-1", "C-1", 100000)], [rbig]), 200, ACK, exact=True)

    t2 = transfer(s, 2, 70000, 1)
    first = _send(
        chk, c, "original 2", t2, 200,
        decline(100000, ["MULE_ACTIVITY"], ["R-BIG"], facts={}),
    )

    same_payload = copy.deepcopy(t2)
    same_payload["received_at"] = ts(2)  # fingerprint must ignore this
    again = c.post_event(same_payload)
    chk.duplicate("duplicate with new received_at", first, again)

    mismatch = copy.deepcopy(t2)
    mismatch["amount"] = 71000
    _send(chk, c, "payload mismatch", mismatch, 409, {"error": "PAYLOAD_MISMATCH"})

    # Two copies in flight at once: both must get the same stored/future reply.
    t3 = transfer(s, 3, 70000, 3)
    two = c.post_many([t3, copy.deepcopy(t3)], stagger=0.0)
    chk.response("inflight a", two[0], 200, decline(100000, ["MULE_ACTIVITY"], ["R-BIG"], facts={}))
    chk.response("inflight b", two[1], 200, decline(100000, ["MULE_ACTIVITY"], ["R-BIG"], facts={}))
    chk.duplicate("inflight identical", two[0], two[1])

    mismatch3 = copy.deepcopy(t3)
    mismatch3["amount"] = 60000
    _send(chk, c, "inflight mismatch", mismatch3, 409, {"error": "PAYLOAD_MISMATCH"})

    _send(chk, c, "state unchanged", transfer(s, 4, 1000, 4), 200, approve(99000, facts={}))


# ---------------------------------------------------------------------------
# gap / stale
# ---------------------------------------------------------------------------
def gap_stale(c: Client, chk: Checker) -> None:
    s = new_sid("GAP")
    _send(chk, c, "start", start(s, [account("A-1", "C-1", 10000)], []), 200, ACK, exact=True)

    t3 = transfer(s, 3, 40000, 3)
    r3 = _send(
        chk, c, "seq 3 waits for 2", t3, 200,
        decline(10000, ["INSUFFICIENT_FUNDS"], facts={}),
    )
    chk.check("gap wait observed", r3.ms >= 1200, f"only {r3.ms:.0f} ms")
    chk.check("gap wait bounded", r3.ms < 5000, f"{r3.ms:.0f} ms")

    _send(chk, c, "late seq 2 is stale", salary(s, 2, 50000, 2), 409, {"error": "STALE_SEQ"})

    dup = c.post_event(copy.deepcopy(t3))
    chk.duplicate("processed seq 3 stays cached", r3, dup)

    _send(chk, c, "recovery 4", transfer(s, 4, 5000, 4), 200, approve(5000, facts={}))
    _send(chk, c, "recovery 5", salary(s, 5, 1000, 5), 200, approve(6000, facts={}))


# ---------------------------------------------------------------------------
# live rules update
# ---------------------------------------------------------------------------
def rules_update_case(c: Client, chk: Checker) -> None:
    s = new_sid("RULE")
    r1 = rule(
        "R-60000",
        "If the amount is 60000 Taka or more, decline it as mule activity and keep checking the rest.",
    )
    _send(chk, c, "start", start(s, [account("A-1", "C-1", 100000)], [r1]), 200, ACK, exact=True)

    t2 = transfer(s, 2, 50000, 1)
    first = _send(chk, c, "old rule approves 50k", t2, 200, approve(50000, facts={}))

    rs = {
        "version": "R-2",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            rule(
                "R-40000",
                "If the amount is 40000 Taka or more, decline it as mule activity and keep checking the rest.",
                priority=10,
            ),
            rule("R-OFF", "Decline it as an account takeover.", priority=5, enabled=False),
        ],
    }
    ru = rules_update(s, 3, rs, 2)
    ru_resp = _send(chk, c, "rules update", ru, 200, ACK, exact=True)

    old_dup = copy.deepcopy(t2)
    old_dup["received_at"] = ts(9)
    chk.duplicate("old decision frozen", first, c.post_event(old_dup))

    ru_dup = c.post_event(copy.deepcopy(ru))
    chk.duplicate("rules update duplicate", ru_resp, ru_dup)

    _send(
        chk, c, "new rule declines 45k", transfer(s, 4, 45000, 3), 200,
        decline(50000, ["MULE_ACTIVITY"], ["R-40000"], facts={}),
    )
    _send(chk, c, "disabled rule ignored", transfer(s, 5, 10000, 4), 200, approve(40000, facts={}))


# ---------------------------------------------------------------------------
# hold capacity
# ---------------------------------------------------------------------------
def hold_capacity(c: Client, chk: Checker) -> None:
    s = new_sid("CAP")
    rhold = rule(
        "R-HOLD",
        "If the amount is 10000 Taka or more, hold it for the analysts as mule activity, "
        "and keep checking the rest.",
    )
    _send(
        chk, c, "start", start(s, [account("A-1", "C-1", 100000)], [rhold], cap=1),
        200, ACK, exact=True,
    )

    _send(
        chk, c, "first hold", transfer(s, 2, 10000, 10), 200,
        hold(90000, ["MULE_ACTIVITY"], ["R-HOLD"], facts={}),
    )
    _send(
        chk, c, "second hold converted", transfer(s, 3, 10000, 20), 200,
        approve(80000, ["HOLD_CAPACITY_EXCEEDED"], ["R-HOLD"], facts={}),
    )
    _send(
        chk, c, "next hour allows hold", transfer(s, 4, 10000, 65), 200,
        hold(70000, ["MULE_ACTIVITY"], ["R-HOLD"], facts={}),
    )


# ---------------------------------------------------------------------------
# freeze
# ---------------------------------------------------------------------------
def freeze(c: Client, chk: Checker) -> None:
    s = new_sid("FRZ")
    rfreeze = rule(
        "R-FREEZE",
        "If the amount is 50000 Taka or more, decline it as mule activity, freeze the account, "
        "and don't check any further rules.",
    )
    _send(chk, c, "start", start(s, [account("A-1", "C-1", 100000)], [rfreeze]), 200, ACK, exact=True)

    _send(
        chk, c, "freeze trigger", transfer(s, 2, 60000, 1), 200,
        decline(100000, ["MULE_ACTIVITY"], ["R-FREEZE"], facts={}, actions=[freeze_action("A-1")]),
    )
    _send(
        chk, c, "frozen debit", transfer(s, 3, 1000, 2), 200,
        decline(100000, ["ACCOUNT_FROZEN"], facts={}),
    )
    _send(chk, c, "credit still works", salary(s, 4, 5000, 3), 200, approve(105000, facts={}))
    _send(
        chk, c, "still frozen", transfer(s, 5, 1000, 4), 200,
        decline(105000, ["ACCOUNT_FROZEN"], facts={}),
    )


# ---------------------------------------------------------------------------
# holds and analyst verdicts
# ---------------------------------------------------------------------------
def holds_verdicts(c: Client, chk: Checker) -> None:
    s = new_sid("HOLD")
    rfraud = rule(
        "R-FRAUD",
        "If the payee has been confirmed as a fraudster by the bank's analysts, decline it as "
        "mule activity and don't check any further rules.",
        priority=10,
    )
    rhold = rule(
        "R-HOLD",
        "If the amount is 20000 Taka or more, hold it for the analysts as mule activity, "
        "and keep checking the rest.",
        priority=20,
    )
    accounts = [account("A-1", "C-1", 100000), account("A-2", "C-2", 50000)]
    _send(chk, c, "start", start(s, accounts, [rfraud, rhold]), 200, ACK, exact=True)

    _send(
        chk, c, "external hold", transfer(s, 2, 30000, 10, payee="X-9"), 200,
        hold(70000, ["MULE_ACTIVITY"], ["R-HOLD"], facts={"counterparty.confirmed_fraud": False}),
    )
    _send(chk, c, "verdict fraud refunds", verdict(s, 3, 2, "FRAUD", 11), 200, ACK, exact=True)
    _send(
        chk, c, "refunded balance", transfer(s, 4, 1000, 12, payee="Y-1"), 200,
        approve(99000, facts={"counterparty.confirmed_fraud": False}),
    )
    _send(
        chk, c, "fraud payee declines", transfer(s, 5, 20000, 13, payee="X-9"), 200,
        decline(99000, ["MULE_ACTIVITY"], ["R-FRAUD"], facts={"counterparty.confirmed_fraud": True}),
    )

    _send(
        chk, c, "internal hold", transfer(s, 6, 20000, 14, payee="A-2", rail="INTERNAL"), 200,
        hold(79000, ["MULE_ACTIVITY"], ["R-HOLD"], facts={"counterparty.confirmed_fraud": False}),
    )
    _send(chk, c, "verdict legit", verdict(s, 7, 6, "LEGIT", 15), 200, ACK, exact=True)
    _send(
        chk, c, "legit internal credits receiver",
        transfer(s, 8, 1000, 16, account="A-2", cust=C2, payee="X-1"), 200,
        approve(69000, facts={"counterparty.confirmed_fraud": False}),
    )

    _send(
        chk, c, "internal hold 2", transfer(s, 9, 20000, 17, payee="A-2", rail="INTERNAL"), 200,
        hold(59000, ["MULE_ACTIVITY"], ["R-HOLD"], facts={"counterparty.confirmed_fraud": False}),
    )
    _send(chk, c, "verdict fraud refunds internal", verdict(s, 10, 9, "FRAUD", 18), 200, ACK, exact=True)
    _send(
        chk, c, "fraud internal did not credit receiver",
        transfer(s, 11, 1000, 19, account="A-2", cust=C2, payee="X-1"), 200,
        approve(68000, facts={"counterparty.confirmed_fraud": False}),
    )

    _send(
        chk, c, "approved transfer", transfer(s, 12, 1000, 20, payee="P-1"), 200,
        approve(78000, facts={"counterparty.confirmed_fraud": False}),
    )
    _send(chk, c, "verdict on approved", verdict(s, 13, 12, "FRAUD", 21), 200, ACK, exact=True)
    _send(
        chk, c, "newly confirmed fraud declines", transfer(s, 14, 1000, 22, payee="P-1"), 200,
        decline(78000, ["MULE_ACTIVITY"], ["R-FRAUD"], facts={"counterparty.confirmed_fraud": True}),
    )


# ---------------------------------------------------------------------------
# session isolation
# ---------------------------------------------------------------------------
def session_isolation(c: Client, chk: Checker) -> None:
    s1, s2 = new_sid("ISO1"), new_sid("ISO2")
    _send(chk, c, "start 1", start(s1, [account("A-1", "C-1", 100000)], []), 200, ACK, exact=True)
    _send(chk, c, "start 2", start(s2, [account("A-1", "C-1", 5000)], []), 200, ACK, exact=True)

    a, b = c.post_many([transfer(s1, 2, 40000, 1), transfer(s2, 2, 40000, 1)], stagger=0.0)
    chk.response("s1 debit", a, 200, approve(60000, facts={}))
    chk.response("s2 insufficient", b, 200, decline(5000, ["INSUFFICIENT_FUNDS"], facts={}))

    a, b = c.post_many([transfer(s1, 3, 5000, 2), salary(s2, 3, 5000, 2)], stagger=0.0)
    chk.response("s1 second debit", a, 200, approve(55000, facts={}))
    chk.response("s2 credit", b, 200, approve(10000, facts={}))

    a, b = c.post_many([salary(s1, 4, 1000, 3), transfer(s2, 4, 10001, 3)], stagger=0.0)
    chk.response("s1 credit", a, 200, approve(56000, facts={}))
    chk.response("s2 boundary insufficient", b, 200, decline(10000, ["INSUFFICIENT_FUNDS"], facts={}))


# ---------------------------------------------------------------------------
# all features + built-ins in one response
# ---------------------------------------------------------------------------
def feature_probe(c: Client, chk: Checker) -> None:
    s = new_sid("FACT")
    _send(chk, c, "start", start(s, [account("A-1", "C-1", 100000)], probe_rules()), 200, ACK, exact=True)

    def money(name: str, ev: dict, decision: str, balance: int) -> None:
        _send(
            chk, c, name, ev, 200,
            {
                "decision": decision,
                "reason_codes": ["NONE"],
                "matched_rules": [],
                "actions": [],
                "balance_after": balance,
            },
        )

    _send(chk, c, "login ok", login(s, 2, 10), 200, ACK, exact=True)
    _send(chk, c, "login fail", login(s, 3, 11, success=False), 200, ACK, exact=True)
    _send(chk, c, "sim swap", sim_swap(s, 4, 12), 200, ACK, exact=True)

    money("transfer new 10k", transfer(s, 5, 10000, 13, payee="X-1", first_seen=None, memo="m1"), "APPROVE", 90000)
    money("transfer repeat 20k", transfer(s, 6, 20000, 14, payee="X-1", first_seen="2026-12-01", memo="m2"), "APPROVE", 70000)
    money("mfs 5k", mfs_cashout(s, 7, 5000, 15, agent="AG-1"), "APPROVE", 65000)
    money("card 300", card_txn(s, 8, 300, 16, card="CARD-1"), "APPROVE", 64700)
    money("bill 1k", bill_pay(s, 9, 1000, 17), "APPROVE", 63700)
    money("transfer new 40k", transfer(s, 10, 40000, 18, payee="X-2", first_seen=None, memo="m3"), "APPROVE", 23700)
    _send(chk, c, "beneficiary add", beneficiary_add(s, 11, 19, payee="X-3"), 200, ACK, exact=True)
    money("transfer to X-3", transfer(s, 12, 1000, 20, payee="X-3", first_seen=None, memo="m4"), "APPROVE", 22700)

    facts = {
        "f.out_count_10m": 5,
        "f.out_count_15m": 7,
        "f.out_count_20m": 7,
        "f.out_count_25m": 7,
        "f.out_count_30m": 7,
        "f.out_cnt_60m": 7,
        "f.out_sum_15m": 77300,
        "f.out_sum_30m": 77300,
        "f.out_sum_30m_inc": 78300,
        "f.out_sum_60m": 77300,
        "f.out_sum_90m": 77300,
        "f.out_new_sum_90m": 51000,
        "f.tr_max_60m": 40000,
        "f.cp_senders_30m": 1,
        "f.payers_60m": 1,
        "f.senders_15m": 1,
        "f.senders_to_cp_60m": 1,
        "f.failed_25m": 1,
        "f.failed_logins_20m": 1,
        "f.failed_logins_30m": 1,
        "f.failed_logins_45m": 1,
        "f.failed_logins_60m": 1,
        "f.mins_since_login": 15,
        "f.mins_since_fail": 14,
        "f.mins_since_sim_swap": 13,
        "f.mins_since_out": 5,
        "f.mins_since_device_change": None,
        "f.mins_since_reset": None,
        "f.agents_90m": 1,
        "f.card_max_120m": 300,
        "f.card_max_30m": 300,
        "f.card_count_10m": 1,
        "f.card_30m": 1,
        "f.card_txn_15m": 1,
        "f.card_cnt_5m": 0,
        "f.small_card_10m": 0,
        "f.dev_big_60m": 3,
        "f.dev_fail_30m": 1,
        "f.dev_people_60m": 1,
        "f.devices_60m": 1,
        "f.last_memo": "m4",
        "f.last_out_memo": "m4",
        "f.last_reset_method": None,
        "f.new_device": None,
        "f.bills_20m": 1,
        "f.cash_max_45m": 5000,
        "f.cash_count_60m": 1,
        "f.cashouts_10m": 1,
        "f.cust_amt_60m": 71000,
        "counterparty.is_new": True,
        "counterparty.first_seen_days": None,
        "counterparty.confirmed_fraud": False,
        "counterparty.mins_since_beneficiary_add": 6,
        "account.balance": 22700,
        "txn.hour": 23,
        "txn.geo_is_home": True,
        "txn.amount_pct_of_monthly_avg": 3,
    }
    _send(
        chk, c, "all facts",
        transfer(s, 13, 1000, 25, payee="X-3", first_seen=None),
        200,
        approve(21700, facts=facts),
    )


SCENARIOS = {
    "health": health,
    "validation": validation,
    "ordering": ordering,
    "duplicates": duplicates,
    "gap_stale": gap_stale,
    "rules_update": rules_update_case,
    "hold_capacity": hold_capacity,
    "freeze": freeze,
    "holds_verdicts": holds_verdicts,
    "session_isolation": session_isolation,
    "feature_probe": feature_probe,
}
