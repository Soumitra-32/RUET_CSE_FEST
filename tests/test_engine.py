"""Engine tests: validation, idempotency, ordering, concurrency, ledger, verdicts."""
import asyncio
import copy
import json
import time

from app import server

CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
        "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}
CUST2 = dict(CUST, id="C-2")
_n = [0]


def run(coro):
    return asyncio.run(coro)


async def send(ev):
    return await server.decide(json.dumps(ev).encode())


def ts(m, h=23):
    return f"2026-12-10T{h:02d}:{m:02d}:00+06:00"


def start(sid, rules, cap=5, bal=100000, bal2=0):
    return {"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": ts(0), "received_at": ts(0),
            "config": {"night_start": ts(0), "night_end": "2026-12-11T04:00:00+06:00",
                       "hold_capacity_per_hour": cap, "gap_timeout_ms": 1500,
                       "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": bal},
                                    {"account_id": "A-2", "customer_id": "C-2", "balance": bal2}],
                       "rules": {"version": "R", "default": {"decision": "APPROVE", "reason": "NONE"},
                                 "rules": rules}}}


def tr(sid, seq, m, amount, payee="X-9", rail="NPSB", acct="A-1", cust=CUST, first_seen=None, memo=None):
    ev = {"session_id": sid, "seq": seq, "type": "TRANSFER", "ts": ts(m), "received_at": ts(m),
          "customer": cust, "account_id": acct, "amount": amount, "rail": rail, "device_id": "D-1",
          "geo": "Dhaka", "counterparty": {"account_id": payee, "bank": "B", "name": "N", "first_seen": first_seen}}
    if memo is not None:
        ev["memo"] = memo
    return ev


def sid():
    _n[0] += 1
    return f"S-T{_n[0]}-{time.time_ns()}"


HOLD_BIG = [{"id": "R1", "priority": 1, "enabled": True,
             "text": "If the amount is 10000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."}]
FREEZE_BIG = [{"id": "R1", "priority": 1, "enabled": True,
               "text": "If the amount is 50000 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules."}]


def test_validation():
    async def go():
        s = sid()
        assert await server.decide(b"{not json") == (400, {"error": "MALFORMED_JSON"})
        assert await server.decide(b"[1,2]") == (400, {"error": "MALFORMED_JSON"})
        assert (await send(tr("NOPE", 2, 1, 10)))[1] == {"error": "UNKNOWN_SESSION"}
        assert (await send(start(s, [])))[0] == 200
        e = tr(s, 2, 1, 10); del e["rail"]
        assert (await send(e)) == (400, {"error": "MISSING_FIELD"})
        e = tr(s, 2, 1, 10); e["amount"] = None
        assert (await send(e)) == (400, {"error": "MISSING_FIELD"})
        for bad in (0, -5, 1.5, True, "10"):
            e = tr(s, 2, 1, 10); e["amount"] = bad
            assert (await send(e)) == (400, {"error": "INVALID_FIELD"}), bad
        e = tr(s, 2, 1, 10); e["rail"] = "SWIFT"
        assert (await send(e)) == (400, {"error": "INVALID_FIELD"})
        e = tr(s, 2, 1, 10); e["ts"] = "2026-12-10 23:00:00"
        assert (await send(e)) == (400, {"error": "INVALID_FIELD"})
        e = tr(s, 2, 1, 10); e["type"] = "WIRE"
        assert (await send(e)) == (400, {"error": "UNKNOWN_TYPE"})
        e = tr(s, 2, 1, 10, acct="A-77")
        assert (await send(e)) == (400, {"error": "UNKNOWN_ACCOUNT"})
        e = tr(s, 2, 1, 10, payee="A-99", rail="INTERNAL")
        assert (await send(e)) == (400, {"error": "UNKNOWN_ACCOUNT"})
        e = tr(s, 2, 1, 10); del e["counterparty"]["first_seen"]
        assert (await send(e)) == (400, {"error": "MISSING_FIELD"})
        # invalid events never took seq 2's turn
        st, b = await send(tr(s, 2, 1, 10))
        assert st == 200 and b["decision"] == "APPROVE" and b["balance_after"] == 99990
    run(go())


def test_duplicates_and_mismatch():
    async def go():
        s = sid()
        await send(start(s, HOLD_BIG))
        r1 = await send(tr(s, 2, 1, 20000))
        assert r1[1]["decision"] == "HOLD"
        upd = {"session_id": s, "seq": 3, "type": "RULES_UPDATE", "ts": ts(2), "received_at": ts(2),
               "rules": {"version": "R2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}}
        assert (await send(upd))[1]["decision"] == "ACK"
        dup = tr(s, 2, 1, 20000); dup["received_at"] = ts(9)
        assert await send(dup) == r1          # same answer even though rules changed
        bad = tr(s, 2, 1, 20001)
        assert await send(bad) == (409, {"error": "PAYLOAD_MISMATCH"})
    run(go())


def test_gap_timeout_and_stale():
    async def go():
        s = sid()
        await send(start(s, []))
        t0 = time.monotonic()
        st, b = await send(tr(s, 3, 2, 100))       # seq 2 is lost
        waited = time.monotonic() - t0
        assert st == 200 and 1.3 < waited < 2.5, waited
        assert b["balance_after"] == 99900
        assert await send(tr(s, 2, 1, 100)) == (409, {"error": "STALE_SEQ"})
    run(go())


def test_out_of_order_wave():
    async def go():
        s = sid()
        await send(start(s, []))

        async def late():
            await asyncio.sleep(0.08)
            return await send(tr(s, 2, 1, 70000))
        t0 = time.monotonic()
        r3, r2 = await asyncio.gather(send(tr(s, 3, 2, 50000)), late())
        assert time.monotonic() - t0 < 1.0
        assert r2[1]["decision"] == "APPROVE" and r2[1]["balance_after"] == 30000
        assert r3[1]["reason_codes"] == ["INSUFFICIENT_FUNDS"] and r3[1]["balance_after"] == 30000
    run(go())


def test_rush_hour_concurrency():
    async def go():
        s = sid()
        await send(start(s, [], bal=10000))
        evs = [tr(s, i + 2, 1, 1000) for i in range(30)]
        import random
        random.shuffle(evs)
        res = await asyncio.gather(*(send(e) for e in evs))
        approved = sum(1 for st, b in res if b["decision"] == "APPROVE")
        assert approved == 10
        by_seq = sorted(zip([e["seq"] for e in evs], res))
        assert [b["decision"] for _, (st, b) in by_seq][:10] == ["APPROVE"] * 10
        assert by_seq[-1][1][1]["balance_after"] == 0
    run(go())


def test_hold_capacity_freeze_verdicts():
    async def go():
        s = sid()
        await send(start(s, HOLD_BIG + [dict(FREEZE_BIG[0], id="R0", priority=0)], cap=1, bal=200000))
        r = (await send(tr(s, 2, 1, 20000)))[1]
        assert r["decision"] == "HOLD" and r["balance_after"] == 180000
        r = (await send(tr(s, 3, 2, 20000)))[1]
        assert r["decision"] == "APPROVE" and r["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
        assert r["matched_rules"] == ["R1"] and r["balance_after"] == 160000
        # next hour: capacity resets
        e = tr(s, 4, 1, 20000); e["ts"] = e["received_at"] = "2026-12-11T00:01:00+06:00"
        r = (await send(e))[1]
        assert r["decision"] == "HOLD" and r["balance_after"] == 140000
        # FRAUD verdict on seq 2: release + payee confirmed fraud
        v = {"session_id": s, "seq": 5, "type": "ANALYST_VERDICT", "ts": "2026-12-11T00:02:00+06:00",
             "received_at": "2026-12-11T00:02:00+06:00", "ref_seq": 2, "verdict": "FRAUD"}
        assert (await send(v))[1]["decision"] == "ACK"
        v2 = dict(v, seq=6, ts="2026-12-11T00:03:00+06:00", received_at="2026-12-11T00:03:00+06:00")
        await send(v2)    # repeated verdict: nothing more
        e = tr(s, 7, 1, 10); e["ts"] = e["received_at"] = "2026-12-11T00:04:00+06:00"
        r = (await send(e))[1]
        assert r["balance_after"] == 160000 - 10
        # freeze
        e = tr(s, 8, 1, 60000); e["ts"] = e["received_at"] = "2026-12-11T00:05:00+06:00"
        r = (await send(e))[1]
        assert r["decision"] == "DECLINE" and r["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
        assert r["matched_rules"] == ["R0"]
        e = tr(s, 9, 1, 5); e["ts"] = e["received_at"] = "2026-12-11T00:06:00+06:00"
        r = (await send(e))[1]
        assert r["reason_codes"] == ["ACCOUNT_FROZEN"] and r["matched_rules"] == [] and r["facts"] == {}
        sal = {"session_id": s, "seq": 10, "type": "SALARY_CREDIT", "ts": "2026-12-11T00:07:00+06:00",
               "received_at": "2026-12-11T00:07:00+06:00", "customer": CUST, "account_id": "A-1",
               "amount": 1000, "source": "ACME"}
        r = (await send(sal))[1]
        assert r["decision"] == "APPROVE" and r["balance_after"] == 159990 + 1000
    run(go())


def test_internal_transfer_and_legit():
    async def go():
        s = sid()
        await send(start(s, HOLD_BIG, bal=50000, bal2=0))
        r = (await send(tr(s, 2, 1, 5000, payee="A-2", rail="INTERNAL")))[1]
        assert r["decision"] == "APPROVE"
        r = (await send(tr(s, 3, 2, 20000, payee="A-2", rail="INTERNAL")))[1]
        assert r["decision"] == "HOLD"
        # A-2 has 5000 only (held one not credited yet)
        r = (await send(tr(s, 4, 3, 6000, acct="A-2", cust=CUST2)))[1]
        assert r["reason_codes"] == ["INSUFFICIENT_FUNDS"]
        v = {"session_id": s, "seq": 5, "type": "ANALYST_VERDICT", "ts": ts(4), "received_at": ts(4),
             "ref_seq": 3, "verdict": "LEGIT"}
        await send(v)
        r = (await send(tr(s, 6, 5, 6000, acct="A-2", cust=CUST2)))[1]
        assert r["decision"] == "APPROVE" and r["balance_after"] == 19000
    run(go())


def test_features_and_confirmed_fraud():
    rules = [{"id": "R1", "priority": 5, "enabled": True,
              "text": "If the payee has been confirmed as a fraudster by the bank's analysts, decline it as mule activity, and keep checking the rest."},
             {"id": "R2", "priority": 5, "enabled": False,
              "text": "If the hour in Dhaka is 23 or more, hold it as mule activity, and keep checking the rest."},
             {"id": "R3", "priority": 9, "enabled": True,
              "text": "If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the 10 minutes before this one is 2 or more, hold it for the analysts as an account takeover and keep checking the rest."}]

    async def go():
        s = sid()
        await send(start(s, rules, bal=100000))
        r = (await send(tr(s, 2, 1, 100, payee="X-BAD")))[1]
        assert r["facts"] == {"counterparty.confirmed_fraud": False, "f.out_count_10m": 0}
        v = {"session_id": s, "seq": 3, "type": "ANALYST_VERDICT", "ts": ts(2), "received_at": ts(2),
             "ref_seq": 2, "verdict": "FRAUD"}
        await send(v)
        r = (await send(tr(s, 4, 3, 100, payee="X-BAD")))[1]
        assert r["decision"] == "DECLINE" and r["matched_rules"] == ["R1"]
        r = (await send(tr(s, 5, 4, 100, payee="X-OK")))[1]
        # history counts the declined one too: seq 2 (min 1) + seq 4 (min 3)
        assert r["facts"]["f.out_count_10m"] == 2
        assert r["decision"] == "HOLD" and r["reason_codes"] == ["ACCOUNT_TAKEOVER"]
    run(go())
