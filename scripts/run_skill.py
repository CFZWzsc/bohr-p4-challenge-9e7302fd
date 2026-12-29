#!/usr/bin/env python3
"""Thin CLI entrypoint for Research Methods & Biostatistics Review Suite.

Supports:
  - --selftest
  - index   --input <dir> --work <dir> [--output <dir>]
  - audit   --input <dir> --work <dir> --output <dir> [--autofix]
  - oneshot --input <dir> --output <dir> [--work <dir>]
  - flat flags: --input <dir> --output <dir> [--work <dir>]
                --case <case.json> --output <result.json> [--work <dir>]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore")
sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from methods_stat_review.audit_contract_gate import (  # noqa: E402
    TARGET_MAX_JSON_BYTES,
    ContractGatekeeper,
    synthesize_oneshot_review,
)
from methods_stat_review.fulltext_locator_parser import ManuscriptRepository  # noqa: E402
from methods_stat_review.rob2_grade_sampl_engine import SamplStatAuditor  # noqa: E402
from methods_stat_review.selftest_suite import run_all_selftests  # noqa: E402

STDOUT_BYTE_CAP = 2000


def _emit_compact_json(payload: dict[str, Any]) -> None:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode("utf-8")) > STDOUT_BYTE_CAP:
        slim = {
            "ok": payload.get("ok"),
            "stage": payload.get("stage"),
            "case_id": payload.get("case_id"),
            "status": payload.get("status"),
            "result_bytes": payload.get("result_bytes"),
            "hard_errors": (payload.get("hard_errors") or [])[:4],
        }
        raw = json.dumps(slim, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.write(raw + "\n")


def _write_diagnostics_csv(output_dir: Path, diag_bundle: dict[str, Any]) -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "stat_diagnostics.csv"
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["check_id", "facet", "category", "epistemic_status", "severity", "locator", "quote", "detail", "suggested_fix"])
    for d in diag_bundle.get("diagnostics") or []:
        writer.writerow([
            d.get("check_id", ""),
            d.get("facet", ""),
            d.get("category", ""),
            d.get("epistemic_status", ""),
            d.get("severity", ""),
            d.get("locator", ""),
            d.get("quote", ""),
            d.get("detail", ""),
            d.get("suggested_fix", ""),
        ])
    csv_path.write_text(buf.getvalue(), encoding="utf-8")
    return csv_path.name


def _cmd_index(input_dir: Path, work_dir: Path, output_dir: Path | None) -> int:
    repo = ManuscriptRepository()
    ms = repo.ingest(input_dir)
    diags = SamplStatAuditor().audit_manuscript(ms)
    idx_md, manifest_p = repo.write_work_artifacts(ms, work_dir, stat_diagnostics=diags)
    csv_written = _write_diagnostics_csv(output_dir, diags) if output_dir is not None else None
    summ = diags.get("summary") or {}
    _emit_compact_json(
        {
            "ok": True,
            "stage": "index",
            "case_id": ms.case_id,
            "input_state": ms.input_state,
            "input_files": len(ms.input_files),
            "spans": len(ms.spans),
            "tables": len(ms.tables),
            "contract_keys": len(ms.contract_keys),
            "review_facets": ms.review_facets,
            "verified_flaws": summ.get("verified_flaws", 0),
            "reporting_omissions": summ.get("reporting_omissions", 0),
            "indexed_paper": idx_md.name,
            "manifest": manifest_p.name,
            "diagnostics_csv": csv_written,
        }
    )
    return 0


def _cmd_audit(input_dir: Path, work_dir: Path, output_dir: Path, autofix: bool) -> int:
    repo = ManuscriptRepository()
    ms = repo.ingest(input_dir)
    if not (work_dir / "paper_manifest.json").is_file():
        diags = SamplStatAuditor().audit_manuscript(ms)
        repo.write_work_artifacts(ms, work_dir, stat_diagnostics=diags)
    gate = ContractGatekeeper.audit(
        manuscript=ms,
        output_dir=output_dir,
        autofix=autofix,
        max_bytes=TARGET_MAX_JSON_BYTES,
    )
    out = gate.to_compact_dict()
    out["stage"] = "audit"
    _emit_compact_json(out)
    return 0 if gate.ok else 2


def _cmd_oneshot(input_dir: Path | None, case_file: Path | None, output_target: Path, work_dir: Path | None) -> int:
    repo = ManuscriptRepository()
    ms = repo.ingest(input_dir=input_dir, case_file=case_file)

    is_json_file = output_target.suffix.lower() == ".json"
    out_dir = output_target.parent if is_json_file else output_target
    res_file = output_target if is_json_file else None
    out_dir.mkdir(parents=True, exist_ok=True)

    if work_dir is not None:
        _, gate = synthesize_oneshot_review(ms, out_dir, work_dir, result_path=res_file)
    else:
        with tempfile.TemporaryDirectory(prefix="msr_work_") as td:
            _, gate = synthesize_oneshot_review(ms, out_dir, Path(td), result_path=res_file)

    out = gate.to_compact_dict()
    out["stage"] = "oneshot"
    _emit_compact_json(out)
    return 0 if gate.ok else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Research Methods & Statistics Review CLI")
    parser.add_argument("--selftest", action="store_true", help="Run 6-scenario adversarial self-test suite")
    parser.add_argument("--input", type=Path, default=None, help="Input directory containing case.json and manuscript files")
    parser.add_argument("--case", type=Path, default=None, help="Direct path to case.json")
    parser.add_argument("--output", "--out", dest="output", type=Path, default=None, help="Output directory or result.json path")
    parser.add_argument("--work", type=Path, default=None, help="Scratch/work directory")
    parser.add_argument("--autofix", action="store_true", help="Enable non-destructive quote snapping, artifact sync & <=20.5KB compaction")

    sub = parser.add_subparsers(dest="command")

    p_idx = sub.add_parser("index", help="Zero-truncation manuscript/table indexing and deterministic stat scan")
    p_idx.add_argument("--input", type=Path, required=True)
    p_idx.add_argument("--work", type=Path, default=Path("/app/work"))
    p_idx.add_argument("--output", "--out", dest="output", type=Path, default=None)

    p_aud = sub.add_parser("audit", help="Verify and losslessly compact Agent-authored result.json")
    p_aud.add_argument("--input", type=Path, required=True)
    p_aud.add_argument("--work", type=Path, default=Path("/app/work"))
    p_aud.add_argument("--output", "--out", dest="output", type=Path, required=True)
    p_aud.add_argument("--autofix", action="store_true")

    p_one = sub.add_parser("oneshot", help="Run full deterministic indexing + synthesis + audit")
    p_one.add_argument("--input", type=Path, default=None)
    p_one.add_argument("--case", type=Path, default=None)
    p_one.add_argument("--output", "--out", dest="output", type=Path, required=True)
    p_one.add_argument("--work", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.selftest:
        summary = run_all_selftests()
        _emit_compact_json(summary)
        return 0 if summary["ok"] else 1

    if args.command == "index":
        return _cmd_index(args.input, args.work, args.output)
    if args.command == "audit":
        return _cmd_audit(args.input, args.work, args.output, args.autofix)
    if args.command == "oneshot":
        return _cmd_oneshot(args.input, args.case, args.output, args.work)

    # Flat-flag fallback (--input/--output or --case/--output)
    if args.output is not None and (args.input is not None or args.case is not None):
        return _cmd_oneshot(args.input, args.case, args.output, args.work)

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
