"""Raw ASGI app: GET /health, POST /decide. Only dependency: uvicorn."""
from __future__ import annotations

import asyncio
import json
import logging
import os

from .keywords import MONEY_TYPES
from .session import Store
from .validation import validate_event

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "WARNING"))
log = logging.getLogger("nightwatch")

STORE = Store()
REQUEST_BUDGET_S = 7.5


def _err(status, code):
    return status, {"error": code}


async def decide(raw: bytes):
    try:
        ev = json.loads(raw)
    except Exception:
        return _err(400, "MALFORMED_JSON")
    if not isinstance(ev, dict):
        return _err(400, "MALFORMED_JSON")
    code = validate_event(ev)
    if code:
        return _err(400, code)
    sid, t = ev["session_id"], ev["type"]
    sess = STORE.get(sid)
    if sess is None:
        if t != "SESSION_START":
            return _err(400, "UNKNOWN_SESSION")
        sess = STORE.create(sid)
    # Account checks (static: accounts are fixed by SESSION_START).
    if t in MONEY_TYPES:
        if ev["account_id"] not in sess.balances:
            return _err(400, "UNKNOWN_ACCOUNT")
        if t == "TRANSFER" and ev["rail"] == "INTERNAL":
            if ev["counterparty"]["account_id"] not in sess.balances:
                return _err(400, "UNKNOWN_ACCOUNT")
    return await sess.submit(ev)


async def _read_body(receive):
    body = b""
    while True:
        msg = await receive()
        if msg["type"] == "http.request":
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                return body
        elif msg["type"] == "http.disconnect":
            return body


async def _send(send, status, obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(data)).encode())]})
    await send({"type": "http.response.body", "body": data})


_gc_task = None


async def _gc_loop():
    while True:
        await asyncio.sleep(600)
        STORE.gc()


async def app(scope, receive, send):
    global _gc_task
    if scope["type"] == "lifespan":
        while True:
            msg = await receive()
            if msg["type"] == "lifespan.startup":
                _gc_task = asyncio.ensure_future(_gc_loop())
                await send({"type": "lifespan.startup.complete"})
            elif msg["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    if scope["type"] != "http":
        return
    path = scope.get("path", "")
    method = scope.get("method", "GET")
    if path in ("/health", "/health/") and method in ("GET", "HEAD"):
        await _send(send, 200, {"status": "ok"})
        return
    if path in ("/decide", "/decide/") and method == "POST":
        raw = await _read_body(receive)
        try:
            status, body = await decide(raw)
        except Exception:
            log.exception("decide crashed")
            status, body = 400, {"error": "MALFORMED_JSON"}
        await _send(send, status, body)
        return
    if path == "/" and method == "GET":
        await _send(send, 200, {"service": "night-watch", "status": "ok"})
        return
    await _send(send, 404, {"error": "NOT_FOUND"})
