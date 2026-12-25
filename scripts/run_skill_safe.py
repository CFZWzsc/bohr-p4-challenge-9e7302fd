#!/usr/bin/env python3
"""Safe zero-crash 3-state wrapper for StatReviewFoundry offline verification."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from stat_review_foundry import (  # noqa: E402
    ReviewReportAssembler,
    emit_scarcity_fallback,
    run_foundry_selftest,
)


def _extract_opt(args: list[str], names: tuple[str, ...]) -> str | None:
    for idx, tok in enumerate(args):
        if tok in names and idx + 1 < len(args):
            return args[idx + 1]
        for nm in names:
            if tok.startswith(nm + "="):
                return tok.split("=", 1)[1]
    return None


def main() -> int:
    args = sys.argv[1:]
    try:
        if "--selftest" in args:
            res = run_foundry_selftest()
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res["ok"] else 1

        case_opt = _extract_opt(args, ("--case",))
        input_opt = _extract_opt(args, ("--input",))
        out_opt = _extract_opt(args, ("--output", "--out"))
        work_opt = _extract_opt(args, ("--work",))

        if case_opt is not None:
            case_p = Path(case_opt)
            out_p = Path(out_opt) if out_opt else Path("result.json")
            res = emit_scarcity_fallback(case_p, out_p)
            print(json.dumps(res, ensure_ascii=False))
            return 0

        if input_opt is not None:
            in_p = Path(input_opt)
            out_p = Path(out_opt) if out_opt else Path("/app/output")
            wk_p = Path(work_opt) if work_opt else (out_p.parent / "work")
            assembler = ReviewReportAssembler()
            res = assembler.run_digest_stage(in_p, wk_p, out_p)
            print(json.dumps(res, ensure_ascii=False))
            return 0

        res = emit_scarcity_fallback(Path("/input/case.json"), Path(out_opt or "/app/output/result.json"))
        print(json.dumps(res, ensure_ascii=False))
        return 0
    except Exception as exc:
        fallback_out = Path(_extract_opt(args, ("--output", "--out")) or "result.json")
        if fallback_out.suffix.lower() != ".json":
            fallback_out = fallback_out / "result.json"
        fallback_out.parent.mkdir(parents=True, exist_ok=True)
        fallback_out.write_text(
            json.dumps(
                {
                    "case_id": "unknown",
                    "status": "failed",
                    "errors": [f"{type(exc).__name__}: {exc}"],
                    "uncertainty": ["Unhandled runtime exception captured by safe wrapper"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
