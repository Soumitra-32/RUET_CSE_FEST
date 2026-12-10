"""Generates tests/fixtures/Night_Watch_Night_1.json: a harder companion to Night_Watch_Night_0.

Same file format as Night 0 (deliveries with wave/block, exact expected status and body),
so `python tests/replay.py BASE_URL tests/fixtures/Night_Watch_Night_1.json` grades it.

Every expected value below is computed by hand from the spec (Problem Statement §7-§10,
Rule Language §1), never recorded from the server. The comments show the arithmetic.

Night layout (4 accounts, 45 seqs, 2 rulesets, 2 out-of-order waves, 1 lost seq):
  A-201/C-201 salaried, Dhaka      opening 120000
  A-202/C-202 elderly 60+, Rajshahi opening  30000
  A-203/C-203 business, Khulna     opening   5000
  A-204/C-204 student, Sylhet      opening      0
  hold_capacity_per_hour = 2, gap_timeout_ms = 1500
"""
import copy
import json
import os

SID = "S-201"
OUT = os.path.join(os.path.dirname(__file__), "fixtures", "Night_Watch_Night_1.json")


def ts(hhmm, sec=0, day=10):
    h, m = hhmm.split(":")
    return f"2026-12-{day:02d}T{int(h):02d}:{int(m):02d}:{sec:02d}+06:00"


def cust(n, segment, age, home, avg, age_days=1200, last_active=1):
    return {"id": f"C-{n}", "segment": segment, "age_band": age, "avg_monthly_out": avg,
            "home_geo": home, "account_age_days": age_days, "last_active_days": last_active}


C201 = cust(201, "SALARIED", "26-35", "Dhaka", 40000)
C202 = cust(202, "ELDERLY", "60+", "Rajshahi", 10000, age_days=5000)
C203 = cust(203, "BUSINESS", "36-45", "Khulna", 200000)
C204 = cust(204, "STUDENT", "18-25", "Sylhet", 3000, age_days=200)
CUST = {"A-201": C201, "A-202": C202, "A-203": C203, "A-204": C204}


def ev(seq, at, typ, day=10, lag=2, **kw):
    e = {"session_id": SID, "seq": seq, "received_at": ts(at, lag, day), "ts": ts(at, 0, day), "type": typ}
    e.update(kw)
    return e


def tr(seq, at, acct, payee, amount, first_seen=None, rail="NPSB", memo="payment", day=10, bank="Eastern Bank",
       name="Payee"):
    e = ev(seq, at, "TRANSFER", day, customer=CUST[acct], account_id=acct, rail=rail, device_id=f"D-{acct[2:]}",
           geo=CUST[acct]["home_geo"],
           counterparty={"account_id": payee, "bank": bank, "name": name, "first_seen": first_seen},
           amount=amount)
    if memo is not None:
        e["memo"] = memo
    return e


def card(seq, at, acct, amount):
    return ev(seq, at, "CARD_TXN", customer=CUST[acct], account_id=acct, card_id="K-204",
              merchant={"id": "M-77", "category": "DIGITAL_GOODS", "country": "SG"}, entry_mode="ONLINE",
              amount=amount)


def verdict(seq, at, ref, v, day=10):
    return ev(seq, at, "ANALYST_VERDICT", day, ref_seq=ref, verdict=v)


ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def money(decision, reasons, matched, bal, facts=None, freeze=None):
    b = {"decision": decision, "reason_codes": reasons, "matched_rules": matched,
         "actions": [{"type": "FREEZE", "account_id": freeze}] if freeze else [], "balance_after": bal,
         "facts": facts if facts is not None else {}}
    return b


def err(code):
    return {"error": code}


# ---------------------------------------------------------------- rulesets ----
# Rule texts reuse phrasings verified by tests/test_compiler.py and Night 0.
R1 = {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
    {"id": "R-OFF", "priority": 1, "enabled": False,
     "text": "If the hour in Dhaka is more than -5, decline it as mule activity and keep checking the rest."},
    {"id": "R-FRAUD", "priority": 5, "enabled": True,
     "text": "If the payee has been confirmed as a fraudster by the bank's analysts, decline it as mule activity, freeze the account, and don't check any further rules."},
    {"id": "R-ATO-01", "priority": 10, "enabled": True,
     "text": "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules."},
    {"id": "R-CARD", "priority": 15, "enabled": True,
     "text": "If the same card was used for 3 or more card payments of 100 Taka or less in the 10 minutes before this one, decline it as card testing and freeze the account, and don't check any further rules."},
    {"id": "R-MULE-01", "priority": 20, "enabled": True,
     "text": "Hold it for the analysts as mule activity when the number of different accounts that sent transfers to this payee in the 30 minutes before this one, including this one, is 3 or more. Keep checking the rest."},
    {"id": "R-SES-01", "priority": 30, "enabled": True,
     "text": "If the payee was added as a beneficiary 30 minutes ago or less and the amount is 20000 Taka or more, hold it for the analysts as a social engineering scam and keep checking the rest."},
    {"id": "R-UNDEF", "priority": 40, "enabled": True,
     "text": "If the customer's risk score is 80 or more, decline it as an account takeover and keep checking the rest."},
]}

R2 = {"version": "R-2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
    {"id": "R-FR2", "priority": 5, "enabled": True,
     "text": "If the payee has been confirmed as a fraudster by the bank's analysts, decline it as mule activity, and keep checking the rest."},
    {"id": "R-BIG", "priority": 10, "enabled": True,
     "text": "If the amount is 10000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."},
    {"id": "R-LOW", "priority": 30, "enabled": True,
     "text": "If the available balance is less than 5000 Taka, hold it for the analysts with no fraud reason, and keep checking the rest."},
    {"id": "R-DRAFT", "priority": 40, "enabled": False, "text": "TBD: ask the desk."},
]}


def f1(confirmed, sim, new, out10, small, cp30, bene):
    """Facts read by the enabled R-1 rules (R-UNDEF reads an undefined name: not graded)."""
    return {"counterparty.confirmed_fraud": confirmed, "f.mins_since_sim_swap": sim, "counterparty.is_new": new,
            "f.out_count_10m": out10, "f.small_card_10m": small, "f.cp_senders_30m": cp30,
            "counterparty.mins_since_beneficiary_add": bene}


def f2(confirmed, balance):
    """Facts read by the enabled R-2 rules (event.amount is never echoed)."""
    return {"counterparty.confirmed_fraud": confirmed, "account.balance": balance}


START = ev(1, "22:00", "SESSION_START", lag=0, config={
    "night_start": ts("22:00"), "night_end": ts("04:00", day=11), "hold_capacity_per_hour": 2, "gap_timeout_ms": 1500,
    "accounts": [{"account_id": "A-201", "customer_id": "C-201", "balance": 120000},
                 {"account_id": "A-202", "customer_id": "C-202", "balance": 30000},
                 {"account_id": "A-203", "customer_id": "C-203", "balance": 5000},
                 {"account_id": "A-204", "customer_id": "C-204", "balance": 0}],
    "rules": R1})


def bad(base, mutate):
    e = copy.deepcopy(base)
    mutate(e)
    return e


D = []   # (event, wave, status, body[, block])


def seq_(e, status, body):
    D.append((e, "seq", status, body))


def ooo(block, e, status, body):
    D.append((e, "ooo", status, body, block))


# ---- 22:00 opening ----------------------------------------------------------
seq_(START, 200, ACK)
seq_(ev(2, "22:02", "LOGIN", customer=C201, device_id="D-201", geo="Dhaka", success=True), 200, ACK)
seq_(START, 200, ACK)                                                   # duplicate SESSION_START: same ACK

# seq 3: known payee (first_seen set), no SIM swap yet. 120000 - 5000 = 115000.
# cp_senders_30m counts this transfer itself -> 1. Card feature has no card key -> null.
T3 = tr(3, "22:04", "A-201", "X-500", 5000, first_seen="2026-10-01", memo="rent")
seq_(T3, 200, money("APPROVE", ["NONE"], [], 115000, f1(False, None, False, 0, None, 1, None)))
seq_(T3, 200, money("APPROVE", ["NONE"], [], 115000, f1(False, None, False, 0, None, 1, None)))   # exact duplicate
seq_(bad(T3, lambda e: e.update(amount=5001)), 409, err("PAYLOAD_MISMATCH"))
seq_(bad(T3, lambda e: e["counterparty"].update(account_id="X-501")), 409, err("PAYLOAD_MISMATCH"))

# ---- invalid events for seq 4: each has exactly one problem, none takes seq 4's turn
T4 = tr(4, "22:06", "A-201", "A-204", 2000, first_seen="2026-11-20", rail="INTERNAL", memo=None)
INVALID_4 = [
    (lambda e: e.update(amount=0), "INVALID_FIELD"),
    (lambda e: e.update(amount=-2000), "INVALID_FIELD"),
    (lambda e: e.update(amount=2000.5), "INVALID_FIELD"),
    (lambda e: e.update(amount="2000"), "INVALID_FIELD"),
    (lambda e: e.update(amount=True), "INVALID_FIELD"),
    (lambda e: e.update(amount=None), "MISSING_FIELD"),
    (lambda e: e.update(rail="SWIFT"), "INVALID_FIELD"),
    (lambda e: e.update(ts="2026-12-10T22:06:00Z"), "INVALID_FIELD"),
    (lambda e: e.update(ts="2026-12-10T24:00:00+06:00"), "INVALID_FIELD"),
    (lambda e: e.update(received_at="2026-12-10 22:06:02"), "INVALID_FIELD"),
    (lambda e: e["counterparty"].pop("first_seen"), "MISSING_FIELD"),
    (lambda e: e["counterparty"].update(first_seen="2026-02-30"), "INVALID_FIELD"),
    (lambda e: e["customer"].update(segment="VIP"), "INVALID_FIELD"),
    (lambda e: e["customer"].update(age_band="60-plus"), "INVALID_FIELD"),
    (lambda e: e["customer"].update(avg_monthly_out="40000"), "INVALID_FIELD"),
    (lambda e: e.pop("device_id"), "MISSING_FIELD"),
    (lambda e: e.update(memo=42), "INVALID_FIELD"),
    (lambda e: e.update(seq="4"), "INVALID_FIELD"),
    (lambda e: e.update(type="WIRE_TRANSFER"), "UNKNOWN_TYPE"),
    (lambda e: e.update(account_id="A-999"), "UNKNOWN_ACCOUNT"),
    (lambda e: e["counterparty"].update(account_id="A-998"), "UNKNOWN_ACCOUNT"),
]
for mut, code in INVALID_4:
    seq_(bad(T4, mut), 400, err(code))

# seq 4: INTERNAL A-201 -> A-204. 115000 - 2000 = 113000; A-204 0 -> 2000.
# out_count_10m (A-201, [21:56, 22:06], current excluded) = seq 3 -> 1.
seq_(T4, 200, money("APPROVE", ["NONE"], [], 113000, f1(False, None, False, 1, None, 1, None)))
seq_(ev(5, "22:08", "SIM_SWAP", customer=C201), 200, ACK)
seq_(ev(6, "22:10", "BENEFICIARY_ADD", customer=C202,
        beneficiary={"account_id": "X-777", "bank": "City Bank", "name": "Help Desk"}), 200, ACK)

# seq 7: R-ATO-01: SIM swap 4 min ago, new payee, out_count_10m [22:02,22:12] = seq 3 + seq 4 = 2 >= 1.
# DECLINE + FREEZE + stop. Balance unchanged 113000.
T7 = tr(7, "22:12", "A-201", "X-600", 3000, first_seen=None, memo="urgent")
B7 = money("DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-01"], 113000, f1(False, 4, True, 2, None, 1, None), freeze="A-201")
seq_(T7, 200, B7)
# seq 8: money in to a frozen account is still credited: 113000 + 10000.
seq_(ev(8, "22:13", "SALARY_CREDIT", customer=C201, account_id="A-201", amount=10000, source="ACME Ltd"),
     200, money("APPROVE", ["NONE"], [], 123000))
# seq 9: frozen -> DECLINE ACCOUNT_FROZEN before rules, facts {}.
seq_(tr(9, "22:14", "A-201", "X-500", 100, first_seen="2026-10-01"), 200,
     money("DECLINE", ["ACCOUNT_FROZEN"], [], 123000))

# ---- 22:20 wave 0: seqs 10, 11, 12 arrive as 12, 10, 11 (three accounts pay X-777) ----
# seq 10 A-202: beneficiary X-777 added 10 min ago and 20000 >= 20000 -> R-SES-01 HOLD.
#   capacity hour 22: 1/2. 30000 - 20000 = 10000.
ooo(0, tr(10, "22:20", "A-202", "X-777", 20000, memo="নাতির চিকিৎসা urgent", bank="City Bank"), 200,
    money("HOLD", ["SOCIAL_ENGINEERING_SCAM"], ["R-SES-01"], 10000, f1(False, None, True, 0, None, 1, 10)))
# seq 11 A-203: senders to X-777 = {A-202, A-203} = 2. Beneficiary add was C-202's, not C-203's -> null.
#   5000 - 1000 = 4000.
ooo(0, tr(11, "22:21", "A-203", "X-777", 1000, bank="City Bank"), 200,
    money("APPROVE", ["NONE"], [], 4000, f1(False, None, True, 0, None, 2, None)))
# seq 12 A-204 (funded only by seq 4): senders = 3 -> R-MULE-01 HOLD. capacity hour 22: 2/2. 2000 - 1500 = 500.
ooo(0, tr(12, "22:22", "A-204", "X-777", 1500, bank="City Bank"), 200,
    money("HOLD", ["MULE_ACTIVITY"], ["R-MULE-01"], 500, f1(False, None, True, 0, None, 3, None)))

# seq 13 A-203 again to X-777: senders in [22:00,22:30] = {202, 203, 204} = 3 -> HOLD, but hour 22 is full
#   -> APPROVE [HOLD_CAPACITY_EXCEEDED], matched kept, debited: 4000 - 500 = 3500.
#   out_count_10m (A-203, [22:20,22:30]) = seq 11 -> 1.
seq_(tr(13, "22:30", "A-203", "X-777", 500, bank="City Bank"), 200,
     money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-MULE-01"], 3500, f1(False, None, True, 1, None, 3, None)))

# ---- 22:35 analyst verdicts ----
seq_(bad(verdict(14, "22:35", 10, "LEGIT"), lambda e: e.update(verdict="legit")), 400, err("INVALID_FIELD"))
seq_(bad(verdict(14, "22:35", 10, "LEGIT"), lambda e: e.update(ref_seq=0)), 400, err("INVALID_FIELD"))
seq_(verdict(14, "22:35", 10, "LEGIT"), 200, ACK)              # captures A-202's 20000 (X-777 is external)
seq_(tr(10, "22:20", "A-202", "X-777", 20000, memo="নাতির চিকিৎসা urgent", bank="City Bank"), 200,
     money("HOLD", ["SOCIAL_ENGINEERING_SCAM"], ["R-SES-01"], 10000, f1(False, None, True, 0, None, 1, 10)))
seq_(verdict(15, "22:36", 12, "FRAUD"), 200, ACK)              # releases 1500 to A-204 (500 -> 2000); X-777 fraudster
seq_(verdict(16, "22:37", 12, "FRAUD"), 200, ACK)              # repeated: nothing more
seq_(verdict(17, "22:38", 3, "FRAUD"), 200, ACK)               # approved transfer: no money effect; X-500 fraudster

# seq 18 A-202 -> X-777 (now a confirmed fraudster): R-FRAUD DECLINE + FREEZE + stop. 10000 unchanged.
#   senders to X-777 in [22:10,22:40] = {202, 203, 204} = 3; beneficiary added 30 min ago (boundary).
seq_(tr(18, "22:40", "A-202", "X-777", 500, first_seen="2026-12-10", bank="City Bank"), 200,
     money("DECLINE", ["MULE_ACTIVITY"], ["R-FRAUD"], 10000, f1(True, None, False, 0, None, 3, 30), freeze="A-202"))
seq_(ev(19, "22:41", "REMITTANCE_IN", customer=C202, account_id="A-202", amount=5000, source_country="AE"),
     200, money("APPROVE", ["NONE"], [], 15000))

# ---- 22:45 card testing on A-204 (balance 2000 after the release) ----
seq_(bad(card(20, "22:45", "A-204", 50), lambda e: e.update(entry_mode="CONTACTLESS")), 400, err("INVALID_FIELD"))
seq_(card(20, "22:45", "A-204", 50), 200, money("APPROVE", ["NONE"], [], 1950, f1(None, None, None, 0, 0, None, None)))
seq_(card(21, "22:46", "A-204", 80), 200, money("APPROVE", ["NONE"], [], 1870, f1(None, None, None, 1, 1, None, None)))
seq_(card(22, "22:47", "A-204", 100), 200, money("APPROVE", ["NONE"], [], 1770, f1(None, None, None, 2, 2, None, None)))
# 3 earlier small payments (50, 80, 100 <= 100) -> R-CARD DECLINE + FREEZE.
seq_(card(23, "22:48", "A-204", 30), 200,
     money("DECLINE", ["CARD_TESTING"], ["R-CARD"], 1770, f1(None, None, None, 3, 3, None, None), freeze="A-204"))

# ---- 23:00 ruleset R-2 ----
seq_(ev(24, "23:00", "RULES_UPDATE", rules=R2), 200, ACK)
seq_(T7, 200, B7)                                              # duplicate after RULES_UPDATE: original answer
# seq 25: 12000 > 3500 -> INSUFFICIENT_FUNDS before rules.
seq_(tr(25, "23:02", "A-203", "X-801", 12000, first_seen="2026-12-01", rail="BEFTN"), 200,
     money("DECLINE", ["INSUFFICIENT_FUNDS"], [], 3500))
seq_(ev(26, "23:03", "SALARY_CREDIT", customer=C203, account_id="A-203", amount=50000, source="Export Co"),
     200, money("APPROVE", ["NONE"], [], 53500))

# ---- 23:05 wave 1 (rush): five 12000 transfers from A-203, shuffled, plus a concurrent duplicate ----
RUSH = {s: tr(s, f"23:{s - 22:02d}", "A-203", "X-801", 12000, first_seen="2026-12-01", rail="BEFTN") for s in range(27, 32)}
RUSH_BODY = {
    27: money("HOLD", ["MULE_ACTIVITY"], ["R-BIG"], 41500, f2(False, 53500)),                     # hour 23: 1/2
    28: money("HOLD", ["MULE_ACTIVITY"], ["R-BIG"], 29500, f2(False, 41500)),                     # hour 23: 2/2
    29: money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-BIG"], 17500, f2(False, 29500)),
    30: money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-BIG"], 5500, f2(False, 17500)),
    31: money("DECLINE", ["INSUFFICIENT_FUNDS"], [], 5500),
}
for s in (27, 28, 29, 30, 31, 28):
    ooo(1, RUSH[s], 200, RUSH_BODY[s])

seq_(verdict(32, "23:15", 27, "FRAUD"), 200, ACK)              # release 12000: 5500 -> 17500; X-801 fraudster
seq_(verdict(33, "23:16", 28, "LEGIT"), 200, ACK)              # capture
# seq 34: X-500 was marked by the FRAUD verdict on approved seq 3 -> R-FR2 DECLINE, no freeze.
seq_(tr(34, "23:17", "A-203", "X-500", 100, first_seen="2026-10-01"), 200,
     money("DECLINE", ["MULE_ACTIVITY"], ["R-FR2"], 17500, f2(True, 17500)))
# seq 35: INTERNAL 13000 -> HOLD by R-BIG, but hour 23 is full (resolved holds don't give capacity back)
#   -> APPROVE, debited 17500 - 13000 = 4500, and the frozen A-201 is credited: 123000 + 13000 = 136000.
seq_(tr(35, "23:18", "A-203", "A-201", 13000, first_seen="2026-06-01", rail="INTERNAL"), 200,
     money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-BIG"], 4500, f2(False, 17500)))
# seq 36: available 4500 < 5000 -> R-LOW HOLD [NONE] -> capacity -> APPROVE. 4400.
seq_(tr(36, "23:19", "A-203", "X-900", 100), 200,
     money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-LOW"], 4400, f2(False, 4500)))

# ---- 00:01 next Dhaka hour: capacity is fresh ----
seq_(tr(37, "00:01", "A-203", "X-900", 200, day=11), 200,
     money("HOLD", ["NONE"], ["R-LOW"], 4200, f2(False, 4400)))
# seq 38 is lost: seq 39 waits gap_timeout_ms, then the night moves on; the late copy is stale.
seq_(ev(39, "00:10", "LOGIN", day=11, customer=C201, device_id="D-201", geo="Dhaka", success=False), 200, ACK)
seq_(tr(38, "00:05", "A-203", "X-900", 1, day=11), 409, err("STALE_SEQ"))
seq_(verdict(40, "00:12", 38, "FRAUD", day=11), 200, ACK)      # given-up seq: no effect
seq_(verdict(41, "00:13", 37, "LEGIT", day=11), 200, ACK)      # capture seq 37's hold
# seq 42: A-201 is still frozen; its balance includes the INTERNAL credit from seq 35.
seq_(tr(42, "00:14", "A-201", "X-500", 1, first_seen="2026-10-01", day=11), 200,
     money("DECLINE", ["ACCOUNT_FROZEN"], [], 136000))
# seq 43 BILL_PAY: 4200 < 5000 -> HOLD, hour 00: 2/2. No payee -> confirmed_fraud null. 4100.
seq_(ev(43, "00:15", "BILL_PAY", day=11, customer=C203, account_id="A-203", amount=100, biller_category="ELECTRICITY"),
     200, money("HOLD", ["NONE"], ["R-LOW"], 4100, f2(None, 4200)))
# seq 44 MFS_CASHOUT: hour 00 full -> APPROVE. 4000.
seq_(ev(44, "00:16", "MFS_CASHOUT", day=11, customer=C203, account_id="A-203", amount=100, agent_id="AG-9",
        geo="Khulna", memo=None), 200, money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-LOW"], 4000, f2(None, 4100)))
seq_(ev(45, "00:20", "SESSION_END", day=11), 200, ACK)

# ---------------------------------------------------------------- write -------
out = {"night": "NW-1", "path": "main",
       "waves": [{"kind": "ooo", "order": [12, 10, 11]}, {"kind": "ooo", "order": [31, 29, 27, 28, 30]}],
       "saved_reference": None, "saved_if_answered": None, "night_taka": None, "deliveries": []}
for item in D:
    e, wave, st, body = item[:4]
    d = {"event": e, "wave": wave, "status": st, "body": body}
    if wave == "ooo":
        d["block"] = item[4]
    out["deliveries"].append(d)

if __name__ == "__main__":
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print(f"wrote {OUT}: {len(out['deliveries'])} deliveries")
