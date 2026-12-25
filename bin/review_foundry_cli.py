#!/usr/bin/env python3
"""Command-line interface for StatReviewFoundry (digest | audit | --selftest | --three-state)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from stat_review_foundry import (  # noqa: E402
    ReviewReportAssembler,
    emit_scarcity_fallback,
    run_foundry_selftest,
)


def _parse_flag_map(tokens: list[str]) -> tuple[dict[str, str], set[str]]:
    kv: dict[str, str] = {}
    flags: set[str] = set()
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.startswith("--"):
            if "=" in tok:
                k, v = tok.split("=", 1)
                kv[k] = v
            elif idx + 1 < len(tokens) and not tokens[idx + 1].startswith("--"):
                kv[tok] = tokens[idx + 1]
                idx += 1
            else:
                flags.add(tok)
        idx += 1
    return kv, flags


def dispatch(argv: list[str]) -> int:
    assembler = ReviewReportAssembler()

    match argv:
        case ["--selftest", *_] | ["selftest", *_]:
            report = run_foundry_selftest()
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 1

        case ["digest", *rest]:
            kv, _ = _parse_flag_map(rest)
            in_dir = Path(kv.get("--input", "/input"))
            wk_dir = Path(kv.get("--work", "/app/work"))
            out_dir = Path(kv.get("--out") or kv.get("--output", "/app/output"))
            summary = assembler.run_digest_stage(in_dir, wk_dir, out_dir)
            print(json.dumps(summary, ensure_ascii=False))
            return 0

        case ["audit", *rest]:
            kv, flags = _parse_flag_map(rest)
            in_dir = Path(kv.get("--input", "/input"))
            wk_dir = Path(kv.get("--work", "/app/work"))
            out_dir = Path(kv.get("--out") or kv.get("--output", "/app/output"))
            autofix = "--autofix" in flags or kv.get("--autofix", "").lower() in {"1", "true", "yes"}
            diag = assembler.run_audit_stage(in_dir, wk_dir, out_dir, autofix=autofix)
            print(json.dumps(diag.to_dict(), ensure_ascii=False, indent=2))
            return 0 if diag.ok else 1

        case ["--three-state", *rest] | ["scarcity", *rest]:
            kv, _ = _parse_flag_map(rest)
            src = Path(kv.get("--case") or kv.get("--input", "/input/case.json"))
            dst = Path(kv.get("--output") or kv.get("--out", "/app/output/result.json"))
            res = emit_scarcity_fallback(src, dst)
            print(json.dumps(res, ensure_ascii=False))
            return 0

        case _:
            kv, flags = _parse_flag_map(argv)
            if "--selftest" in flags:
                report = run_foundry_selftest()
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 0 if report["ok"] else 1
            if "--case" in kv:
                res = emit_scarcity_fallback(Path(kv["--case"]), Path(kv.get("--output") or kv.get("--out", "result.json")))
                print(json.dumps(res, ensure_ascii=False))
                return 0
            print(
                json.dumps(
                    {
                        "usage": [
                            "review_foundry_cli.py digest --input /input --work /app/work --out /app/output",
                            "review_foundry_cli.py audit --input /input --work /app/work --out /app/output --autofix",
                            "review_foundry_cli.py --selftest",
                        ]
                    },
                    ensure_ascii=False,
                )
            )
            return 0


def main() -> int:
    try:
        return dispatch(sys.argv[1:])
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
