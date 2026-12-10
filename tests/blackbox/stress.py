"""Load and limit harness for Night Watch.

Each virtual "night" is an independent session.  Money events are sent in
ascending waves, shuffled *inside* each wave (so ordering is genuinely
out-of-order without accidentally tripping the gap timeout), with optional
duplicates, dropped seqs and late copies of those dropped seqs.

It checks invariants rather than rule decisions:

* every delivered event gets 200 APPROVE (the synthetic rules never match),
* duplicate replies are byte-identical,
* every delivered seq debits exactly 100 Taka once,
* dropped seqs come back as 409 STALE_SEQ after the session has moved past
  them,
* no 5xx/transport errors, and latency stays under ``--limit-ms``.

Usage::

    python tests/blackbox/stress.py
    python tests/blackbox/stress.py --profile light
    python tests/blackbox/stress.py --profile heavy --dup-rate 0.2
    python tests/blackbox/stress.py --events 1000 --nights 1 --wave 50
    python tests/blackbox/stress.py --rules 250
    python tests/blackbox/stress.py --drop-rate 0.05 --late-delay 4.5
    python tests/blackbox/stress.py --base http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import copy
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import (  # noqa: E402
    Client,
    account,
    mfs_cashout,
    running_server,
    session_end,
    start,
)
from probe_rules import PROBES  # noqa: E402

PROFILES = {
    "light": dict(nights=3, events=30, wave=15, dup_rate=0.05, drop_rate=0.0, rules=0, parallel=3),
    "default": dict(nights=5, events=100, wave=20, dup_rate=0.05, drop_rate=0.0, rules=0, parallel=5),
    "heavy": dict(nights=10, events=250, wave=30, dup_rate=0.10, drop_rate=0.02, rules=0, parallel=10),
    "extreme": dict(nights=20, events=500, wave=40, dup_rate=0.10, drop_rate=0.02, rules=0, parallel=10),
    "rules": dict(nights=2, events=60, wave=20, dup_rate=0.05, drop_rate=0.0, rules=250, parallel=2),
}


def synthetic_rules(n: int) -> list[dict]:
    """n never-matching rules, reusing the full feature vocabulary.

    Thresholds are raised to 1e9 so even a 1,000,000 Taka opening balance does
    not trigger the account.balance probe.
    """
    if n <= 0:
        return []
    base = [text for _, text in PROBES]
    out: list[dict] = []
    for i in range(n):
        text = base[i % len(base)].replace("999999", str(1_000_000_000 + i))
        if i >= len(base) and str(1_000_000_000 + i) not in text:
            text += " " * (1 + i // len(base))
        out.append(
            {
                "id": f"R-ST-{i:04d}",
                "priority": 1000 + i,
                "enabled": True,
                "text": f"If {text}, hold it for the analysts as mule activity, and keep checking the rest.",
            }
        )
    return out


@dataclass
class NightResult:
    idx: int
    failures: list[str] = field(default_factory=list)
    latencies: list[float] = field(default_factory=list)
    requests: int = 0
    duplicate_pairs: int = 0
    late_ok: int = 0
    late_total: int = 0


def run_night(client: Client, idx: int, args) -> NightResult:
    out = NightResult(idx)
    rng = random.Random(args.seed * 100003 + idx)
    sid = f"STRESS-{args.seed}-{idx}"
    opening = args.balance
    amount = 100

    rs = client.post_event(
        start(sid, [account("A-1", "C-1", opening)], synthetic_rules(args.rules)),
        timeout=args.timeout,
    )
    out.requests += 1
    out.latencies.append(rs.ms)
    if rs.status != 200 or (rs.body or {}).get("decision") != "ACK":
        out.failures.append(f"start: status={rs.status} body={rs.body or rs.error}")
        return out

    money = [
        mfs_cashout(sid, seq, amount, seq, account="A-1", agent=f"AG-{idx % 7}", geo="Dhaka")
        for seq in range(2, args.events + 2)
    ]
    by_seq = {e["seq"]: e for e in money}

    drop_n = int(len(money) * max(0.0, min(1.0, args.drop_rate)))
    dropped = set(rng.sample([e["seq"] for e in money], drop_n)) if drop_n else set()
    delivered = [e for e in money if e["seq"] not in dropped]

    records: dict[int, list] = {}
    for offset in range(0, len(delivered), args.wave):
        chunk = delivered[offset : offset + args.wave]
        batch = list(chunk)
        for ev in chunk:
            if rng.random() < args.dup_rate:
                batch.append(copy.deepcopy(ev))
        rng.shuffle(batch)  # out-of-order inside the wave
        responses = client.post_many(batch, stagger=args.stagger)
        for ev, resp in zip(batch, responses):
            records.setdefault(ev["seq"], []).append(resp)
            out.requests += 1
            out.latencies.append(resp.ms)
            if resp.status == 0:
                out.failures.append(f"seq {ev['seq']}: transport {resp.error}")
            elif resp.status >= 500:
                out.failures.append(f"seq {ev['seq']}: HTTP {resp.status}")

    # Force the session past every remaining hole, then late-copy the holes.
    end = session_end(sid, len(money) + 2, len(money) + 3)
    er = client.post_event(end, timeout=args.timeout)
    out.requests += 1
    out.latencies.append(er.ms)
    if er.status != 200 or (er.body or {}).get("decision") != "ACK":
        out.failures.append(f"session_end: status={er.status} body={er.body or er.error}")

    if dropped:
        if args.late_delay:
            time.sleep(args.late_delay)
        for seq in sorted(dropped):
            resp = client.post_event(by_seq[seq], timeout=args.timeout)
            out.requests += 1
            out.latencies.append(resp.ms)
            out.late_total += 1
            if resp.status == 409 and (resp.body or {}).get("error") == "STALE_SEQ":
                out.late_ok += 1
            else:
                out.failures.append(
                    f"late seq {seq}: expected 409 STALE_SEQ, got {resp.status} {resp.body}"
                )

    # Duplicate copies must be byte-identical.
    for seq, replies in records.items():
        if len(replies) < 2:
            continue
        out.duplicate_pairs += len(replies) - 1
        first = replies[0]
        for again in replies[1:]:
            if again.status != first.status or again.body != first.body:
                out.failures.append(
                    f"seq {seq}: duplicate mismatch {again.status}/{again.body} != "
                    f"{first.status}/{first.body}"
                )

    # Every delivered seq must be processed exactly once, in seq order.
    processed = 0
    for seq in sorted(e["seq"] for e in delivered):
        reply = records.get(seq, [None])[0]
        if reply is None:
            out.failures.append(f"seq {seq}: no response recorded")
            continue
        if reply.status != 200:
            out.failures.append(f"delivered seq {seq}: expected 200, got {reply.status} {reply.body}")
            continue
        body = reply.body or {}
        if body.get("decision") != "APPROVE":
            out.failures.append(
                f"seq {seq}: expected APPROVE, got {body.get('decision')} "
                f"{body.get('matched_rules')}"
            )
        processed += 1
        expected_balance = opening - amount * processed
        if body.get("balance_after") != expected_balance:
            out.failures.append(
                f"seq {seq}: balance {body.get('balance_after')} != {expected_balance}"
            )

    return out


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return values[min(len(values) - 1, int(p * (len(values) - 1)))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", choices=sorted(PROFILES), default="default")
    ap.add_argument("--base", help="target an already-running service")
    ap.add_argument("--nights", type=int)
    ap.add_argument("--events", type=int, help="money events per night")
    ap.add_argument("--wave", type=int, help="events per concurrent wave")
    ap.add_argument("--dup-rate", type=float, dest="dup_rate")
    ap.add_argument("--drop-rate", type=float, dest="drop_rate")
    ap.add_argument("--rules", type=int, help="synthetic rules in SESSION_START")
    ap.add_argument("--parallel", type=int, help="nights in flight")
    ap.add_argument("--stagger", type=float, default=0.0, help="delay between threads in a wave")
    ap.add_argument("--late-delay", type=float, dest="late_delay", help="sleep before late copies")
    ap.add_argument("--balance", type=int, default=1_000_000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=15.0)
    ap.add_argument("--limit-ms", type=float, default=8000.0, dest="limit_ms")
    args = ap.parse_args(argv)

    profile = PROFILES[args.profile]
    for key, value in profile.items():
        if getattr(args, key) is None:
            setattr(args, key, value)
    if args.late_delay is None:
        args.late_delay = 0.0
    args.nights = max(1, args.nights)
    args.events = max(0, args.events)
    args.wave = max(1, args.wave)
    args.parallel = max(1, args.parallel)

    print(
        f"profile={args.profile} nights={args.nights} events={args.events} "
        f"wave={args.wave} dup={args.dup_rate:.2f} drop={args.drop_rate:.2f} rules={args.rules}"
    )

    try:
        with running_server(args.base) as base:
            client = Client(base, timeout=args.timeout)
            results: list[NightResult] = []
            with ThreadPoolExecutor(max_workers=args.parallel) as pool:
                futures = {
                    pool.submit(run_night, client, i, args): i for i in range(args.nights)
                }
                for fut in as_completed(futures):
                    idx = futures[fut]
                    try:
                        res = fut.result()
                    except Exception as exc:  # keep other nights running
                        res = NightResult(idx, failures=[f"crashed: {exc!r}"])
                    results.append(res)
                    status = "ok" if not res.failures else f"{len(res.failures)} failed"
                    print(
                        f"  night {idx + 1:02d}/{args.nights}: "
                        f"{res.requests} req, {res.duplicate_pairs} dup, "
                        f"{res.late_ok}/{res.late_total} stale, {status}"
                    )
    except Exception as exc:
        print(f"server/harness error: {exc}", file=sys.stderr)
        return 2

    results.sort(key=lambda r: r.idx)
    failures = [(r.idx, f) for r in results for f in r.failures]
    latencies = [x for r in results for x in r.latencies]
    requests = sum(r.requests for r in results)
    dup_pairs = sum(r.duplicate_pairs for r in results)
    late_ok = sum(r.late_ok for r in results)
    late_total = sum(r.late_total for r in results)

    print("\nsummary")
    print(f"  requests       : {requests}")
    print(f"  duplicate pairs: {dup_pairs}")
    print(f"  late copies    : {late_ok}/{late_total} stale as expected")
    if latencies:
        print(
            f"  latency ms     : p50={_pct(latencies, .50):.1f} "
            f"p95={_pct(latencies, .95):.1f} p99={_pct(latencies, .99):.1f} "
            f"max={max(latencies):.1f}"
        )
        if _pct(latencies, .99) > args.limit_ms:
            failures.append((-1, f"p99 {_pct(latencies, .99):.1f} ms > {args.limit_ms:.0f} ms"))

    if failures:
        print(f"\n{len(failures)} failure(s):")
        for idx, msg in failures[:40]:
            loc = "global" if idx < 0 else f"night {idx + 1}"
            print(f"  {loc}: {msg}")
        if len(failures) > 40:
            print(f"  ... {len(failures) - 40} more")
        return 1

    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
