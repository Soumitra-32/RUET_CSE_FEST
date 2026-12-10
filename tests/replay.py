"""Replay a Night file (Night_Watch_Night_0.json format) against a running service.

usage: python tests/replay.py [BASE_URL] [night.json ...]
Sends 'seq' deliveries one by one, 'ooo' blocks concurrently in wave order
(50 ms stagger), and grades every check like the grader does.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

GRADED = ("decision", "reason_codes", "matched_rules", "actions", "balance_after")


def post(base, ev):
    data = json.dumps(ev).encode()
    req = urllib.request.Request(base + "/decide", data=data, headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def grade(exp_status, exp_body, status, body):
    fails = []
    if status != exp_status:
        fails.append(f"status {status} != {exp_status}")
    if exp_status != 200:
        if body.get("error") != exp_body.get("error"):
            fails.append(f"error {body.get('error')} != {exp_body.get('error')}")
        return fails
    for k in GRADED:
        if k == "balance_after" and k not in exp_body:
            continue
        if body.get(k) != exp_body.get(k):
            fails.append(f"{k}: got {body.get(k)!r} expected {exp_body.get(k)!r}")
    for k, v in (exp_body.get("facts") or {}).items():
        got = (body.get("facts") or {}).get(k, "<absent>")
        if got != v:
            fails.append(f"facts.{k}: got {got!r} expected {v!r}")
    return fails


def replay(base, path, fresh_session=True):
    night = json.load(open(path, encoding="utf-8"))
    sid = None
    if fresh_session:
        sid = "T-" + uuid.uuid4().hex[:8]
    dels = night["deliveries"]
    waves = {i: w for i, w in enumerate(night.get("waves", []))}
    total = passed = 0
    i = 0
    results = {}

    def run(d, idx):
        ev = dict(d["event"])
        if sid:
            ev["session_id"] = sid
        results[idx] = post(base, ev)

    while i < len(dels):
        d = dels[i]
        if d.get("wave") == "ooo":
            blk = d.get("block", 0)
            group = []
            while i < len(dels) and dels[i].get("wave") == "ooo" and dels[i].get("block", 0) == blk:
                group.append(i)
                i += 1
            order = waves.get(blk, {}).get("order")
            if order:
                group.sort(key=lambda j: order.index(dels[j]["event"]["seq"]) if dels[j]["event"]["seq"] in order else 99)
            ths = []
            for j in group:
                th = threading.Thread(target=run, args=(dels[j], j))
                th.start()
                ths.append(th)
                time.sleep(0.05)
            for th in ths:
                th.join()
        else:
            run(d, i)
            i += 1
    for idx, d in enumerate(dels):
        status, body = results[idx]
        f = grade(d["status"], d["body"], status, body)
        n = 1 + len(GRADED) + len((d["body"] or {}).get("facts") or {})
        total += n
        passed += n - len(f)
        mark = "OK " if not f else "XX "
        print(f"{mark} seq={d['event'].get('seq')} {d['event'].get('type')}: {status} {json.dumps(body)[:160]}")
        for x in f:
            print("      ", x)
    print(f"{path}: {passed}/{total} checks passed")
    return passed, total


if __name__ == "__main__":
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    files = sys.argv[2:] or ["tests/fixtures/Night_Watch_Night_0.json"]
    for f in files:
        replay(base.rstrip("/"), f)
