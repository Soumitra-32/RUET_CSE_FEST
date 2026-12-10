"""Check that the LLM (e.g. Cerebras) is reachable and translates a rule.

usage (PowerShell, after setting OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL):
    python tests/check_llm.py
Never prints your key.
"""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import llm  # noqa: E402

RULE = ("If the customer's SIM was swapped 30 minutes ago or less and the amount is 20000 Taka or more, "
        "then decline it as an account takeover, freeze the account, and don't check any further rules.")

print("OPENAI_API_KEY set :", bool(os.environ.get("OPENAI_API_KEY")))
print("OPENAI_BASE_URL    :", os.environ.get("OPENAI_BASE_URL", "(default OpenAI)"))
print("OPENAI_MODEL       :", os.environ.get("OPENAI_MODEL", "(default gpt-4o-mini)"))
print("LLM_TIMEOUT_S      :", llm.TIMEOUT_S)
if not llm.available():
    sys.exit("FAIL: no API key in the environment of this terminal.")

print("\n1) Raw call ...")
t = time.time()
try:
    raw = llm._call(RULE)
    print(f"   OK in {time.time() - t:.2f}s. Reply starts: {raw[:200]!r}")
except Exception as e:
    sys.exit(f"   FAIL after {time.time() - t:.2f}s: {e}\n   (401 = bad key, 404 = wrong model/base URL, "
             f"429 = rate limit/quota used up, timeout = raise LLM_TIMEOUT_S)")

print("\n2) Full translate (what the server uses) ...")
t = time.time()
try:
    res = asyncio.run(llm.translate(RULE))
    print(f"   OK in {time.time() - t:.2f}s")
    print("   ", json.dumps(res, default=str))
    if res is None:
        print("   WARNING: reply was not a valid rule; server would fall back to the parser.")
except Exception as e:
    print(f"   FAIL after {time.time() - t:.2f}s: {e}")
    if time.time() - t >= llm.TIMEOUT_S:
        print("   Too slow for the timeout: try a faster model or LLM_TIMEOUT_S=5.")
