"""HTTP load test: N nights in parallel, each with a 30-request rush. usage: python tests/loadtest.py [BASE]"""
import json, sys, time, threading, urllib.request, uuid
from concurrent.futures import ThreadPoolExecutor
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
        "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}
RULE = "If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the 10 minutes before this one is 5 or more, hold it for the analysts as an account takeover and keep checking the rest."
def post(ev):
    req = urllib.request.Request(BASE + "/decide", data=json.dumps(ev).encode(), headers={"content-type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, json.loads(r.read()), time.time() - t
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read()), time.time() - t
def night(_):
    sid = "L-" + uuid.uuid4().hex[:8]
    ts = lambda m: f"2026-12-10T23:{m:02d}:00+06:00"
    post({"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": ts(0), "received_at": ts(0),
          "config": {"night_start": ts(0), "night_end": ts(59), "hold_capacity_per_hour": 3, "gap_timeout_ms": 1500,
                     "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 20000}],
                     "rules": {"version": "R", "default": {"decision": "APPROVE", "reason": "NONE"},
                               "rules": [{"id": "R1", "priority": 1, "enabled": True, "text": RULE}]}}})
    evs = [{"session_id": sid, "seq": i, "type": "MFS_CASHOUT", "ts": ts(i), "received_at": ts(i), "customer": CUST,
            "account_id": "A-1", "amount": 1000, "agent_id": "AG", "geo": "Dhaka"} for i in range(2, 32)]
    with ThreadPoolExecutor(30) as ex: res = list(ex.map(post, evs))
    return res
t0 = time.time()
with ThreadPoolExecutor(20) as ex: all_res = list(ex.map(night, range(20)))
lat = sorted(r[2] for res in all_res for r in res)
bad = [r for res in all_res for r in res if r[0] != 200]
finals = [res[-1][1]["balance_after"] for res in all_res]
print(f"requests={len(lat)} errors={len(bad)} p50={lat[len(lat)//2]*1000:.0f}ms p99={lat[int(len(lat)*.99)]*1000:.0f}ms max={lat[-1]*1000:.0f}ms total={time.time()-t0:.1f}s")
print("final balances all equal:", len(set(finals)) == 1, finals[0])
