"""Generates tests/fixtures/Night_Test_1.json (hand-computed expectations)."""
import json
C = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
     "home_geo": "Dhaka", "account_age_days": 900, "last_active_days": 1}
SID = "S-T1"
def hm(m): return f"2026-12-10T{22+m//60:02d}:{m%60:02d}:00+06:00"
def base(seq, m, typ, **kw):
    e = {"session_id": SID, "seq": seq, "received_at": hm(m), "ts": hm(m), "type": typ}
    e.update(kw); return e
def tr(seq, m, cp, amt):
    return base(seq, m, "TRANSFER", customer=C, account_id="A-1", rail="NPSB", device_id="D-1",
                geo="Dhaka", counterparty={"account_id": cp, "bank": "B", "name": "N", "first_seen": None if cp != "X-1" or seq == 2 else "2026-11-01"},
                amount=amt, memo="t")
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
rules = {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
 {"id": "R-BIG", "priority": 10, "enabled": True,
  "text": "Decline a transfer of 60000 Taka or more as mule activity, and keep checking the rest."},
 {"id": "R-NEW", "priority": 20, "enabled": True,
  "text": "Hold a transfer to a payee this customer has never paid before when the amount is at least 20000 Taka, as a social engineering scam, and keep checking the rest."}]}
start = base(1, 0, "SESSION_START", config={"night_start": hm(0), "night_end": "2026-12-11T04:00:00+06:00",
   "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
   "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000}], "rules": rules})
def ap(b): return {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": b}
dels = [
 (start, "seq", 200, ACK),
 (tr(2, 5, "X-1", 5000), "seq", 200, ap(95000)),                       # new payee but <20000
 (tr(3, 10, "X-2", 25000), "seq", 200, {"decision": "HOLD", "reason_codes": ["SOCIAL_ENGINEERING_SCAM"],
    "matched_rules": ["R-NEW"], "actions": [], "balance_after": 70000}),  # new payee >=20000
 (tr(4, 15, "X-1", 65000), "seq", 200, {"decision": "DECLINE", "reason_codes": ["MULE_ACTIVITY"],
    "matched_rules": ["R-BIG"], "actions": [], "balance_after": 70000}),  # known payee, big
 (tr(4, 15, "X-1", 65000), "seq", 200, {"decision": "DECLINE", "reason_codes": ["MULE_ACTIVITY"],
    "matched_rules": ["R-BIG"], "actions": [], "balance_after": 70000}),  # exact duplicate -> same answer
 (tr(4, 15, "X-1", 64000), "seq", 409, {"error": "PAYLOAD_MISMATCH"}),
 (tr(6, 20, "X-1", 2000), "ooo", 200, ap(65000)),
 (tr(5, 19, "X-1", 3000), "ooo", 200, ap(67000)),
 (base(7, 30, "SESSION_END"), "seq", 200, ACK),
]
out = {"night": "T-01", "path": "main", "waves": [{"kind": "ooo", "order": [6, 5]}],
       "saved_reference": 0, "saved_if_answered": 0, "night_taka": None, "deliveries": []}
for ev, wave, st, body in dels:
    d = {"event": ev, "wave": wave, "status": st, "body": body}
    if wave == "ooo": d["block"] = 0
    out["deliveries"].append(d)
json.dump(out, open("tests/fixtures/Night_Test_1.json", "w"), indent=1)
