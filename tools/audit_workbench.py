#!/usr/bin/env python3
"""Command-line workbench for offline methodological & statistical manuscript review.

Subcommands:
  scan      --input DIR --work DIR --out DIR
  finalize  --input DIR --work DIR --out DIR [--autofix]
  --selftest
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from method_audit_core import run_finalize, run_scan, run_self_diagnostics  # noqa: E402


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Offline research methods & statistics audit CLI")
    parser.add_argument("--selftest", action="store_true", help="Run built-in 8-scenario diagnostics")
    sub = parser.add_subparsers(dest="cmd")

    p_scan = sub.add_parser("scan", help="Ingest manuscript files and run deterministic pre-audit")
    p_scan.add_argument("--input", type=Path, default=Path("/input"))
    p_scan.add_argument("--work", type=Path, default=Path("/app/work"))
    p_scan.add_argument("--out", "--output", dest="out", type=Path, default=Path("/app/output"))

    p_fin = sub.add_parser("finalize", help="Non-blocking contract alignment, quote snap, and 22 KB compaction")
    p_fin.add_argument("--input", type=Path, default=Path("/input"))
    p_fin.add_argument("--work", type=Path, default=Path("/app/work"))
    p_fin.add_argument("--out", "--output", dest="out", type=Path, default=Path("/app/output"))
    p_fin.add_argument("--autofix", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.selftest:
            diag = run_self_diagnostics()
            print(json.dumps(diag, ensure_ascii=False, indent=2))
            return 0 if diag["ok"] else 1
        if args.cmd == "scan":
            summary = run_scan(args.input, args.work, args.out)
            print(json.dumps(summary, ensure_ascii=False))
            return 0
        if args.cmd == "finalize":
            report = run_finalize(args.input, args.work, args.out, autofix=bool(args.autofix))
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0  # Strictly non-blocking: never kill agent turn with exit != 0
        print(json.dumps({"ok": True, "usage": ["scan", "finalize --autofix", "--selftest"]}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
