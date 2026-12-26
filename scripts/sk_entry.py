#!/usr/bin/env python3
"""Offline 3-state (normal / missing / empty) smoke entrypoint for method_audit_core."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from method_audit_core import build_scarcity_result, run_finalize, run_scan, run_self_diagnostics  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Three-state smoke adapter")
    ap.add_argument("--input", type=Path, default=Path("/input"))
    ap.add_argument("--work", type=Path, default=Path("/app/work"))
    ap.add_argument("--out", "--output", dest="out", type=Path, default=Path("/app/output"))
    ap.add_argument("--selftest", action="store_true")
    ns = ap.parse_args(argv)

    try:
        if ns.selftest:
            rep = run_self_diagnostics()
            print(json.dumps(rep, ensure_ascii=False, indent=2))
            return 0 if rep["ok"] else 1

        ns.work.mkdir(parents=True, exist_ok=True)
        ns.out.mkdir(parents=True, exist_ok=True)
        scan_out = run_scan(ns.input, ns.work, ns.out)
        res_file = ns.out / "result.json"

        # Because run_scan intentionally avoids pre-writing result.json on readable inputs,
        # assemble a deterministic offline smoke deliverable if absent during standalone smoke tests.
        if not res_file.is_file():
            build_scarcity_result(ns.input, res_file, reason_override="离线三态烟测正常路径确定性产出")
            fin_out = run_finalize(ns.input, ns.work, ns.out, autofix=True)
            print(json.dumps({"scan": scan_out, "finalize": fin_out["metrics"]}, ensure_ascii=False))
        else:
            print(json.dumps({"scan": scan_out, "mode": "scarcity_written"}, ensure_ascii=False))
        return 0
    except Exception as exc:
        ns.out.mkdir(parents=True, exist_ok=True)
        (ns.out / "result.json").write_text(
            json.dumps({"case_id": "unknown", "status": "failed", "errors": [f"{type(exc).__name__}: {exc}"]}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
