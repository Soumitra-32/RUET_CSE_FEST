"""Per-night state, ordering, idempotency and the decision pipeline.

Concurrency model: one asyncio event loop, one process. Every session has exactly
one drain task that processes events strictly in seq order, so balances can never
race. Requests park on a Future until their seq has been processed.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field

from .evaluator import eval_cond, facts_read
from .features import MISSING, compute_fact
from .keywords import IN_TYPES, OUT_TYPES, is_graded_fact
from .rulecompiler import CompiledRuleset, compile_ruleset
from .validation import parse_ts

log = logging.getLogger("nightwatch")

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def fingerprint(ev: dict) -> str:
    d = {k: v for k, v in ev.items() if k != "received_at"}
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass
class HistEntry:
    seq: int
    ev: dict
    ts: int


@dataclass
class Pending:
    ev: dict
    fp: str
    arrival: float
    future: asyncio.Future


@dataclass
class Hold:
    account: str
    amount: int
    to_account: str | None
    open: bool = True


class Session:
    def __init__(self, sid: str):
        self.sid = sid
        self.next_seq = 1
        self.gap_s = 1.5
        self.hold_cap = 0
        self.balances: dict[str, int] = {}
        self.ruleset: CompiledRuleset | None = None
        self.responses: dict[int, tuple[int, dict, str]] = {}
        self.given_up: set[int] = set()
        self.pending: dict[int, Pending] = {}
        self.history: list[HistEntry] = []
        self.by_seq: dict[int, HistEntry] = {}
        self.holds: dict[int, Hold] = {}
        self.hold_used: dict[str, int] = {}
        self.frozen: set[str] = set()
        self.fraud_payees: set[str] = set()
        self.draining = False
        self.wakeup = asyncio.Event()
        self.last_touch = time.monotonic()

    # ---- ledger ---------------------------------------------------------------
    def available(self, acct):
        return self.balances.get(acct, MISSING)

    # ---- ordering -------------------------------------------------------------
    async def submit(self, ev: dict) -> tuple[int, dict]:
        """Entry point for a structurally valid event of this session."""
        self.last_touch = time.monotonic()
        seq = ev["seq"]
        fp = fingerprint(ev)
        stored = self.responses.get(seq)
        if stored is not None:
            status, body, sfp = stored
            if sfp != fp:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            return status, body
        if seq in self.given_up or seq < self.next_seq:
            return 409, {"error": "STALE_SEQ"}
        p = self.pending.get(seq)
        if p is not None:
            if p.fp != fp:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            return await asyncio.shield(p.future)
        fut = asyncio.get_running_loop().create_future()
        self.pending[seq] = Pending(ev, fp, time.monotonic(), fut)
        self.wakeup.set()
        if not self.draining:
            self.draining = True
            asyncio.ensure_future(self._drain())
        return await asyncio.shield(fut)

    async def _drain(self):
        try:
            while self.pending:
                p = self.pending.get(self.next_seq)
                if p is not None:
                    del self.pending[self.next_seq]
                    try:
                        status, body = await self._process(p.ev)
                    except Exception:  # never let one bad event kill the night
                        log.exception("process failed sid=%s seq=%s", self.sid, self.next_seq)
                        status, body = 200, self._fallback_body(p.ev)
                    self.responses[self.next_seq] = (status, body, p.fp)
                    self.next_seq += 1
                    if not p.future.done():
                        p.future.set_result((status, body))
                    continue
                # Blocked on a missing seq: wait for it, at most gap_timeout.
                first = min(self.pending)
                deadline = min(x.arrival for x in self.pending.values()) + self.gap_s
                now = time.monotonic()
                if now >= deadline:
                    for s in range(self.next_seq, first):
                        self.given_up.add(s)
                    self.next_seq = first
                    continue
                self.wakeup.clear()
                try:
                    await asyncio.wait_for(self.wakeup.wait(), timeout=deadline - now)
                except asyncio.TimeoutError:
                    pass
        finally:
            self.draining = False

    def _fallback_body(self, ev):
        t = ev.get("type")
        if t in OUT_TYPES or t in IN_TYPES:
            return {"decision": "APPROVE" if t in IN_TYPES else "DECLINE", "reason_codes": ["NONE"],
                    "matched_rules": [], "actions": [],
                    "balance_after": self.balances.get(ev.get("account_id")), "facts": {},
                    "explanation": "internal error"}
        return dict(ACK)

    # ---- processing -----------------------------------------------------------
    async def _process(self, ev: dict) -> tuple[int, dict]:
        t = ev["type"]
        ts = parse_ts(ev["ts"])
        if t == "SESSION_START":
            return await self._session_start(ev, ts)
        if t == "RULES_UPDATE":
            status, body = await self._rules_update(ev)
            self._remember(ev, ts)
            return status, body
        if t in IN_TYPES:
            self._remember(ev, ts)
            acct = ev["account_id"]
            self.balances[acct] = self.balances.get(acct, 0) + ev["amount"]
            return 200, {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [],
                         "actions": [], "balance_after": self.balances[acct], "facts": {},
                         "explanation": f"Money in: credited {ev['amount']} Taka to {acct}."}
        if t in OUT_TYPES:
            body = self._money_out(ev, ts)
            self._remember(ev, ts)
            return 200, body
        if t == "ANALYST_VERDICT":
            self._verdict(ev)
        self._remember(ev, ts)
        return 200, dict(ACK)

    def _remember(self, ev, ts):
        h = HistEntry(ev["seq"], ev, ts)
        self.history.append(h)
        self.by_seq[ev["seq"]] = h

    async def _session_start(self, ev, ts):
        cfg = ev["config"]
        self.hold_cap = cfg["hold_capacity_per_hour"]
        self.gap_s = cfg["gap_timeout_ms"] / 1000.0
        for a in cfg["accounts"]:
            self.balances[a["account_id"]] = a["balance"]
        self._remember(ev, ts)
        rs = cfg["rules"]
        try:
            self.ruleset = await compile_ruleset(rs)
        except Exception:
            log.exception("SESSION_START compile failed sid=%s", self.sid)
            self.ruleset = CompiledRuleset.default_only(rs)
            return 422, {"error": "COMPILATION_FAILED"}
        return 200, dict(ACK)

    async def _rules_update(self, ev):
        try:
            self.ruleset = await compile_ruleset(ev["rules"])
        except Exception:
            log.exception("RULES_UPDATE compile failed sid=%s", self.sid)
            return 422, {"error": "COMPILATION_FAILED"}
        return 200, dict(ACK)

    def _verdict(self, ev):
        ref = ev["ref_seq"]
        verdict = ev["verdict"]
        h = self.by_seq.get(ref)
        hold = self.holds.get(ref)
        if hold is not None and hold.open:
            hold.open = False
            if verdict == "FRAUD":
                self.balances[hold.account] = self.balances.get(hold.account, 0) + hold.amount
            else:
                if hold.to_account is not None:
                    self.balances[hold.to_account] = self.balances.get(hold.to_account, 0) + hold.amount
        if verdict == "FRAUD" and h is not None and h.ev.get("type") == "TRANSFER":
            payee = (h.ev.get("counterparty") or {}).get("account_id")
            if payee is not None:
                self.fraud_payees.add(payee)

    def _money_out(self, ev, ts) -> dict:
        acct = ev["account_id"]
        amount = ev["amount"]
        seq = ev["seq"]
        to_acct = None
        if ev["type"] == "TRANSFER" and ev.get("rail") == "INTERNAL":
            to_acct = ev["counterparty"]["account_id"]

        def out(decision, reasons, matched, actions, facts, expl):
            return {"decision": decision, "reason_codes": reasons, "matched_rules": matched,
                    "actions": actions, "balance_after": self.balances.get(acct),
                    "facts": facts, "explanation": expl}

        # step 2: frozen
        if acct in self.frozen:
            return out("DECLINE", ["ACCOUNT_FROZEN"], [], [], {},
                       f"DECLINE: account {acct} is frozen.")
        # step 3: funds
        bal = self.balances.get(acct, 0)
        if bal < amount:
            return out("DECLINE", ["INSUFFICIENT_FUNDS"], [], [], {},
                       f"DECLINE: available balance {bal} is lower than amount {amount}.")
        # step 4: rules
        rs = self.ruleset
        cache: dict = {}

        def get_fact(name):
            if name in cache:
                return cache[name]
            v = compute_fact(name, ev, ts, self)
            cache[name] = v
            return v

        facts: dict = {}
        matched: list = []
        if rs is None:
            decision, reasons, freeze = "APPROVE", ["NONE"], False
        else:
            for r in rs.rules:
                for f in r.facts:
                    if is_graded_fact(f) and f not in facts:
                        v = get_fact(f)
                        facts[f] = None if v is MISSING else v
            matched_rules = []
            for r in rs.rules:
                if eval_cond(r.when, get_fact):
                    matched_rules.append(r)
                    if r.stop:
                        break
            matched = [r.id for r in matched_rules]
            if not matched_rules:
                decision, reasons, freeze = rs.default_decision, [rs.default_reason], False
            else:
                decision = max((r.decision for r in matched_rules), key=lambda d: SEVERITY[d])
                reasons = []
                for r in matched_rules:
                    if r.reason != "NONE" and r.reason not in reasons:
                        reasons.append(r.reason)
                if not reasons:
                    reasons = ["NONE"]
                freeze = any(r.decision == "DECLINE" and r.freeze for r in matched_rules)
        # step 5: hold capacity
        hour_key = ev["ts"][:13]
        if decision == "HOLD":
            if self.hold_used.get(hour_key, 0) >= self.hold_cap:
                decision = "APPROVE"
                reasons = ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.hold_used[hour_key] = self.hold_used.get(hour_key, 0) + 1
        # step 6: freeze
        actions = []
        if decision == "DECLINE" and freeze:
            actions = [{"type": "FREEZE", "account_id": acct}]
            self.frozen.add(acct)
        # step 7: apply
        if decision == "APPROVE":
            self.balances[acct] = bal - amount
            if to_acct is not None:
                self.balances[to_acct] = self.balances.get(to_acct, 0) + amount
        elif decision == "HOLD":
            self.balances[acct] = bal - amount
            self.holds[seq] = Hold(acct, amount, to_acct)
        fact_txt = ", ".join(f"{k}={json.dumps(v)}" for k, v in facts.items())
        if matched:
            expl = f"{decision} by {', '.join(matched)} ({', '.join(reasons)})"
        else:
            expl = f"{decision} by default ({', '.join(reasons)})"
        if fact_txt:
            expl += f"; facts: {fact_txt}."
        return out(decision, reasons, matched, actions, facts, expl)


class Store:
    def __init__(self):
        self.sessions: dict[str, Session] = {}

    def get(self, sid):
        return self.sessions.get(sid)

    def create(self, sid):
        s = Session(sid)
        self.sessions[sid] = s
        return s

    def gc(self, max_idle_s=72 * 3600):
        now = time.monotonic()
        for sid in [k for k, s in self.sessions.items()
                    if now - s.last_touch > max_idle_s and not s.pending]:
            del self.sessions[sid]
