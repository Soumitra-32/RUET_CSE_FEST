"""Run the Night Watch black-box demo / edge-case suite.

    python tests/blackbox/run_demo.py
    python tests/blackbox/run_demo.py --base http://127.0.0.1:8000
    python tests/blackbox/run_demo.py --list
    python tests/blackbox/run_demo.py --only duplicates,gap_stale
    python tests/blackbox/run_demo.py --verbose

Without ``--base`` the runner starts one local uvicorn worker on a free port,
waits for ``/health``, runs the scenarios, and shuts it down again.
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from edge_cases import SCENARIOS  # noqa: E402
from harness import Checker, Client, running_server, summarize  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", help="target an already-running service instead of spawning one")
    ap.add_argument("--only", help="comma-separated scenario names")
    ap.add_argument("--list", action="store_true", help="list scenarios and exit")
    ap.add_argument("--verbose", action="store_true", help="print every passing check")
    ap.add_argument("--timeout", type=float, default=15.0, help="per-request timeout (s)")
    args = ap.parse_args(argv)

    if args.list:
        for name in SCENARIOS:
            print(name)
        return 0

    if args.only:
        names = [n.strip() for n in args.only.split(",") if n.strip()]
        unknown = [n for n in names if n not in SCENARIOS]
        if unknown:
            print(f"unknown scenario(s): {', '.join(unknown)}", file=sys.stderr)
            print(f"available: {', '.join(SCENARIOS)}", file=sys.stderr)
            return 2
    else:
        names = list(SCENARIOS)

    chk = Checker(verbose=args.verbose)
    try:
        with running_server(args.base) as base:
            print(f"Night Watch demo suite -> {base}")
            client = Client(base, timeout=args.timeout)
            for name in names:
                print(f"\n[{name}]")
                try:
                    SCENARIOS[name](client, chk)
                except Exception:
                    last = traceback.format_exc().splitlines()[-1]
                    chk.check(f"{name} crashed", False, last)
                    if args.verbose:
                        traceback.print_exc()
    except Exception as exc:
        print(f"\nserver/harness error: {exc}", file=sys.stderr)
        return 2

    return summarize(chk)


if __name__ == "__main__":
    raise SystemExit(main())
