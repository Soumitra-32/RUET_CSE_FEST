"""Shared helpers for the Night Watch demo / edge-case suite.

Stdlib only (same style as ``tests/replay.py``).  This folder is a manual
black-box harness: it never imports the application under test, so it cannot
silently inherit a bug from ``app/``.

Run everything with::

    python tests/blackbox/run_demo.py

or point it at an already-running service::

    python tests/blackbox/run_demo.py --base http://127.0.0.1:8000
"""
from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DHK = timezone(timedelta(hours=6))
NIGHT_ZERO = datetime(2026, 12, 10, 23, 0, 0, tzinfo=DHK)

# ---------------------------------------------------------------------------
# Event builders
# ---------------------------------------------------------------------------
DEFAULT_CUSTOMER = {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 1000,
    "last_active_days": 1,
    "avg_monthly_out": 30000,
    "home_geo": "Dhaka",
}


def ts(minute: int = 0) -> str:
    """Dhaka timestamp, minute 0 = 2026-12-10T23:00:00+06:00."""
    dt = NIGHT_ZERO + timedelta(minutes=minute)
    return dt.strftime("%Y-%m-%dT%H:%M:%S+06:00")


def new_sid(prefix: str = "D") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def customer(cid: str = "C-1", **over) -> dict:
    c = dict(DEFAULT_CUSTOMER)
    c["id"] = cid
    c.update(over)
    return c


C1 = customer("C-1")
C2 = customer("C-2")


def account(account_id: str, customer_id: str, balance: int) -> dict:
    return {"account_id": account_id, "customer_id": customer_id, "balance": balance}


def rule(rid: str, text: str, priority: int = 10, enabled: bool = True) -> dict:
    return {"id": rid, "priority": priority, "enabled": enabled, "text": text}


def ruleset(
    rules: list | None = None,
    *,
    default_decision: str = "APPROVE",
    default_reason: str = "NONE",
    version: str = "R-DEMO",
) -> dict:
    return {
        "version": version,
        "default": {"decision": default_decision, "reason": default_reason},
        "rules": list(rules or []),
    }


def event(sid: str, seq: int, typ: str, minute: int, **fields) -> dict:
    ev = {
        "session_id": sid,
        "seq": seq,
        "type": typ,
        "ts": ts(minute),
        "received_at": ts(minute),
    }
    ev.update(fields)
    return ev


def start(
    sid: str,
    accounts: list,
    rules: list | None = None,
    *,
    cap: int = 5,
    gap_ms: int = 1500,
    minute: int = 0,
) -> dict:
    return {
        "session_id": sid,
        "seq": 1,
        "type": "SESSION_START",
        "ts": ts(minute),
        "received_at": ts(minute),
        "config": {
            "night_start": ts(0),
            "night_end": ts(300),
            "hold_capacity_per_hour": cap,
            "gap_timeout_ms": gap_ms,
            "accounts": accounts,
            "rules": ruleset(rules),
        },
    }


def login(
    sid: str,
    seq: int,
    minute: int,
    *,
    success: bool = True,
    device: str = "D-1",
    geo: str = "Dhaka",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "LOGIN",
        minute,
        customer=cust or C1,
        device_id=device,
        geo=geo,
        success=success,
    )


def sim_swap(sid: str, seq: int, minute: int, *, cust: dict | None = None) -> dict:
    return event(sid, seq, "SIM_SWAP", minute, customer=cust or C1)


def device_change(
    sid: str,
    seq: int,
    minute: int,
    *,
    old: str = "D-1",
    new: str = "D-2",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "DEVICE_CHANGE",
        minute,
        customer=cust or C1,
        old_device_id=old,
        new_device_id=new,
    )


def password_reset(
    sid: str,
    seq: int,
    minute: int,
    *,
    method: str = "SMS_OTP",
    device: str = "D-1",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "PASSWORD_RESET",
        minute,
        customer=cust or C1,
        device_id=device,
        method=method,
    )


def beneficiary_add(
    sid: str,
    seq: int,
    minute: int,
    *,
    payee: str = "X-3",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "BENEFICIARY_ADD",
        minute,
        customer=cust or C1,
        beneficiary={"account_id": payee, "bank": "Other Bank", "name": "Payee"},
    )


def transfer(
    sid: str,
    seq: int,
    amount: int,
    minute: int,
    *,
    payee: str = "X-1",
    first_seen: str | None = None,
    rail: str = "NPSB",
    account: str = "A-1",
    cust: dict | None = None,
    device: str = "D-1",
    geo: str = "Dhaka",
    memo: str | None = None,
    bank: str = "Other Bank",
    name: str = "Payee",
) -> dict:
    ev = event(
        sid,
        seq,
        "TRANSFER",
        minute,
        customer=cust or C1,
        account_id=account,
        amount=amount,
        rail=rail,
        device_id=device,
        geo=geo,
        counterparty={
            "account_id": payee,
            "bank": bank,
            "name": name,
            "first_seen": first_seen,
        },
    )
    if memo is not None:
        ev["memo"] = memo
    return ev


def mfs_cashout(
    sid: str,
    seq: int,
    amount: int,
    minute: int,
    *,
    account: str = "A-1",
    agent: str = "AG-1",
    geo: str = "Dhaka",
    cust: dict | None = None,
    memo: str | None = None,
) -> dict:
    ev = event(
        sid,
        seq,
        "MFS_CASHOUT",
        minute,
        customer=cust or C1,
        account_id=account,
        amount=amount,
        agent_id=agent,
        geo=geo,
    )
    if memo is not None:
        ev["memo"] = memo
    return ev


def card_txn(
    sid: str,
    seq: int,
    amount: int,
    minute: int,
    *,
    card: str = "CARD-1",
    account: str = "A-1",
    entry_mode: str = "ONLINE",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "CARD_TXN",
        minute,
        customer=cust or C1,
        account_id=account,
        amount=amount,
        card_id=card,
        merchant={"id": "M-1", "category": "GROCERY", "country": "BD"},
        entry_mode=entry_mode,
    )


def bill_pay(
    sid: str,
    seq: int,
    amount: int,
    minute: int,
    *,
    account: str = "A-1",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "BILL_PAY",
        minute,
        customer=cust or C1,
        account_id=account,
        amount=amount,
        biller_category="UTILITY",
    )


def salary(
    sid: str,
    seq: int,
    amount: int,
    minute: int,
    *,
    account: str = "A-1",
    source: str = "EMPLOYER",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "SALARY_CREDIT",
        minute,
        customer=cust or C1,
        account_id=account,
        amount=amount,
        source=source,
    )


def remittance(
    sid: str,
    seq: int,
    amount: int,
    minute: int,
    *,
    account: str = "A-1",
    source_country: str = "AE",
    cust: dict | None = None,
) -> dict:
    return event(
        sid,
        seq,
        "REMITTANCE_IN",
        minute,
        customer=cust or C1,
        account_id=account,
        amount=amount,
        source_country=source_country,
    )


def verdict(sid: str, seq: int, ref_seq: int, verdict: str, minute: int) -> dict:
    return event(
        sid,
        seq,
        "ANALYST_VERDICT",
        minute,
        ref_seq=ref_seq,
        verdict=verdict,
    )


def rules_update(sid: str, seq: int, rs: dict, minute: int) -> dict:
    return event(sid, seq, "RULES_UPDATE", minute, rules=rs)


def session_end(sid: str, seq: int, minute: int) -> dict:
    return event(sid, seq, "SESSION_END", minute)


# ---------------------------------------------------------------------------
# Expected response helpers (hand-computed, not taken from app code)
# ---------------------------------------------------------------------------
ACK = {
    "decision": "ACK",
    "reason_codes": ["NONE"],
    "matched_rules": [],
    "actions": [],
}


def money_body(
    decision: str,
    balance: int,
    reasons: tuple | list = ("NONE",),
    matched: tuple | list = (),
    actions: tuple | list = (),
    facts: dict | None = None,
) -> dict:
    return {
        "decision": decision,
        "reason_codes": list(reasons),
        "matched_rules": list(matched),
        "actions": list(actions),
        "balance_after": balance,
        "facts": dict(facts or {}),
    }


def approve(balance: int, facts: dict | None = None, **kw) -> dict:
    return money_body("APPROVE", balance, facts=facts, **kw)


def hold(balance: int, reasons, matched, facts: dict | None = None, **kw) -> dict:
    return money_body("HOLD", balance, reasons, matched, facts=facts, **kw)


def decline(balance: int, reasons, matched=(), facts: dict | None = None, actions=(), **kw) -> dict:
    return money_body("DECLINE", balance, reasons, matched, actions=actions, facts=facts, **kw)


def freeze_action(account_id: str = "A-1") -> dict:
    return {"type": "FREEZE", "account_id": account_id}


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------
@dataclass
class Response:
    status: int
    body: dict | None
    ms: float
    text: str = ""
    error: str | None = None


class Client:
    def __init__(self, base: str, timeout: float = 15.0):
        self.base = base.rstrip("/")
        self.timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        data: bytes | None = None,
        timeout: float | None = None,
    ) -> Response:
        headers = {"content-type": "application/json"} if data is not None else {}
        req = urllib.request.Request(
            self.base + path, data=data, headers=headers, method=method
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
                status = resp.status
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            status = exc.code
        except Exception as exc:  # transport failure / timeout
            return Response(0, None, (time.perf_counter() - t0) * 1000, error=repr(exc))
        ms = (time.perf_counter() - t0) * 1000
        text = raw.decode("utf-8", "replace")
        try:
            body = json.loads(text)
        except Exception:
            body = None
        return Response(status, body, ms, text)

    def get(self, path: str, timeout: float | None = None) -> Response:
        return self.request("GET", path, timeout=timeout)

    def post_raw(self, raw: bytes, timeout: float | None = None) -> Response:
        return self.request("POST", "/decide", raw, timeout=timeout)

    def post_event(self, ev: dict, timeout: float | None = None) -> Response:
        return self.post_raw(
            json.dumps(ev, ensure_ascii=False).encode("utf-8"), timeout=timeout
        )

    def post_many(
        self, events: list[dict], *, stagger: float = 0.05
    ) -> list[Response]:
        """POST events concurrently, starting them in list order."""
        results: list[Response | None] = [None] * len(events)

        def worker(i: int) -> None:
            results[i] = self.post_event(events[i])

        threads = []
        for i, ev in enumerate(events):
            th = threading.Thread(target=worker, args=(i,))
            th.start()
            threads.append(th)
            if stagger and i + 1 < len(events):
                time.sleep(stagger)
        for th in threads:
            th.join()
        return [r for r in results if r is not None]


# ---------------------------------------------------------------------------
# Local server lifecycle
# ---------------------------------------------------------------------------
def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@contextlib.contextmanager
def running_server(base: str | None = None, startup_timeout: float = 25.0):
    """Yield a base URL. Spawn one uvicorn worker unless a base is supplied."""
    if base:
        yield base.rstrip("/")
        return

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    log_path = Path(tempfile.gettempdir()) / f"night-watch-demo-{os.getpid()}-{port}.log"
    log = open(log_path, "w", encoding="utf-8")
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.server:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--workers",
        "1",
        "--no-access-log",
    ]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
    )
    try:
        deadline = time.time() + startup_timeout
        probe = Client(url, timeout=1.0)
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            if probe.get("/health").status == 200:
                yield url
                return
            time.sleep(0.15)
        log.flush()
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
        raise RuntimeError(f"server did not start on {url}\n{tail}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)
        log.close()
        try:
            log_path.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Checker
# ---------------------------------------------------------------------------
class Checker:
    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.passed = 0
        self.failed = 0
        self.failures: list[str] = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        if ok:
            self.passed += 1
            if self.verbose:
                print(f"  ok   {name}")
        else:
            self.failed += 1
            msg = f"{name}: {detail}" if detail else name
            self.failures.append(msg)
            print(f"  FAIL {msg}")

    def eq(self, name: str, got, want) -> None:
        self.check(name, got == want, f"got {got!r} want {want!r}")

    def response(
        self,
        name: str,
        r: Response,
        status: int,
        want: dict | None = None,
        *,
        exact: bool = False,
    ) -> None:
        self.eq(f"{name} status", r.status, status)
        if r.status == 0:
            self.check(f"{name} transport", False, r.error or "no response")
            return
        if r.status != status:
            self.check(f"{name} body", False, json.dumps(r.body)[:300])
            return
        if status != 200:
            if want is not None:
                self.eq(f"{name} error", (r.body or {}).get("error"), want.get("error"))
            return
        if exact:
            self.eq(f"{name} body", r.body, want)
            return
        body = r.body or {}
        if want is None:
            return
        for key in ("decision", "reason_codes", "matched_rules", "actions"):
            if key in want:
                self.eq(f"{name} {key}", body.get(key), want[key])
        if "balance_after" in want:
            self.eq(f"{name} balance_after", body.get("balance_after"), want["balance_after"])
        if "facts" in want:
            self.eq(f"{name} facts", body.get("facts"), want["facts"])

    def duplicate(self, name: str, first: Response, again: Response) -> None:
        self.eq(f"{name} status", again.status, first.status)
        self.eq(f"{name} body", again.body, first.body)


def summarize(checker: Checker) -> int:
    total = checker.passed + checker.failed
    print(f"\n{checker.passed}/{total} checks passed", end="")
    if checker.failed:
        print(f"  ({checker.failed} FAILED)")
    else:
        print("  \u2713")
    return 0 if checker.failed == 0 else 1
