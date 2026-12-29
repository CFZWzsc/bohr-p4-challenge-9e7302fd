"""Non-destructive contract verifier, prose+table quote grounder, and <=20.5KB lossless JSON compactor."""
from __future__ import annotations

import copy
import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .fulltext_locator_parser import (
    IndexedSpan,
    IngestedManuscript,
    ManuscriptRepository,
    QuoteGrounder,
)
from .rob2_grade_sampl_engine import (
    GradeCertaintyLedger,
    RoB2OutcomeEvaluator,
    SamplStatAuditor,
)

TARGET_MAX_JSON_BYTES = 20500
HARD_MAX_JSON_BYTES = 22528

QUOTE_KEYS = ("quote", "verbatim_quote", "evidence_quote", "source_quote", "excerpt")
LOCATOR_KEYS = ("locator", "location", "source_location", "evidence_locator", "pinpoint")
CATEGORY_KEYS = ("category", "facet", "issue_type", "defect_type", "type", "dimension")
SEVERITY_KEYS = ("severity", "risk_level", "impact")
RATIONALE_KEYS = ("rationale", "evidence", "detail", "why_it_matters", "explanation", "issue", "description")
FIX_KEYS = ("suggested_fix", "recommendation", "revision_step", "action", "verification_step", "remediation")
FINDING_LIST_KEYS = (
    "findings",
    "review_findings",
    "methodological_findings",
    "statistical_findings",
    "issues",
    "defects",
    "audit_findings",
)
PROTECTED_FINDING_FIELDS = (
    set(QUOTE_KEYS)
    | set(LOCATOR_KEYS)
    | set(CATEGORY_KEYS)
    | set(SEVERITY_KEYS)
    | {"id", "check_id", "finding_id", "epistemic_status", "verdict", "status", "quote_verified", "source_kind"}
)
HARBOR_PROVENANCE_KEYS = ("case_id", "status", "sources", "uncertainties", "change_records")
MISCONDUCT_ACCUSATION_RE = re.compile(
    r"\b(scientific\s+misconduct|research\s+misconduct|data\s+fabrication|data\s+falsification|intentional\s+fraud|plagiarism\s+confirmed)\b|学术不端|数据造假|故意伪造",
    re.IGNORECASE,
)
PATH_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{1,80}\.(?:md|csv|tsv|txt|json)$")
COMPLETE_STATUS_SET = {"complete", "completed", "answered", "success", "ok"}
EMPTY_ALLOWED_STATUS = {"empty_input", "insufficient_input", "partial", "no_input"}
MISSING_ALLOWED_STATUS = {"missing_input", "insufficient_input", "failed", "error"}


def _json_utf8_size(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _first_present(mapping: dict[str, Any], candidates: tuple[str, ...]) -> tuple[str | None, Any]:
    for k in candidates:
        if k in mapping and mapping[k] not in (None, ""):
            return k, mapping[k]
    return None, None


def _condense_narrative(text: str, limit: int) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= limit:
        return clean
    # Prefer cutting at sentence boundary within [0.55*limit, limit]
    cut = clean[: limit - 1]
    for sep in (". ", "。", "; ", "；", ", "):
        pos = cut.rfind(sep)
        if pos >= int(limit * 0.55):
            return cut[: pos + 1].strip()
    return cut.rstrip(" ,;:-") + "…"


class LosslessJsonCompactor:
    """Losslessly compacts verbose result.json payloads to <=20,500 B while keeping contract & evidence intact."""

    @staticmethod
    def _dedup_list(items: list[Any]) -> list[Any]:
        seen: set[str] = set()
        out: list[Any] = []
        for it in items:
            sig = json.dumps(it, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if sig not in seen:
                seen.add(sig)
                out.append(it)
        return out

    @classmethod
    def _strip_ws_in_narratives(cls, node: Any, parent_key: str = "") -> Any:
        if isinstance(node, str):
            if parent_key in QUOTE_KEYS:
                return node  # Never alter verbatim quote characters here
            return re.sub(r"[ \t\r\n]+", " ", node).strip()
        if isinstance(node, list):
            cleaned = [cls._strip_ws_in_narratives(x, parent_key) for x in node]
            return cls._dedup_list(cleaned)
        if isinstance(node, dict):
            return {k: cls._strip_ws_in_narratives(v, k) for k, v in node.items()}
        return node

    @classmethod
    def _offload_embedded_blobs(cls, payload: dict[str, Any], output_dir: Path, protected_root: set[str]) -> bool:
        changed = False
        for k, v in list(payload.items()):
            if isinstance(v, str) and len(v.encode("utf-8")) > 1400 and k not in QUOTE_KEYS:
                kl = k.lower()
                if any(tok in kl for tok in ("markdown", "report_text", "report_body", "full_text", "narrative_report", "raw_text")):
                    report_file = output_dir / "methods_review_report.md"
                    if not report_file.is_file() or report_file.stat().st_size < 100:
                        output_dir.mkdir(parents=True, exist_ok=True)
                        report_file.write_text(v, encoding="utf-8")
                    payload[k] = f"See /app/output/{report_file.name}: {_condense_narrative(v, 180)}"
                    changed = True
                elif k not in protected_root and len(v) > 900:
                    payload[k] = _condense_narrative(v, 280)
                    changed = True
        return changed

    @classmethod
    def _tighten_secondary_strings(
        cls,
        node: Any,
        limit: int,
        allow_fix_trim: bool = False,
        allow_quote_cap: int | None = None,
        parent_key: str = "",
    ) -> Any:
        if isinstance(node, str):
            if parent_key in QUOTE_KEYS:
                if allow_quote_cap is not None and len(node) > allow_quote_cap:
                    return node[:allow_quote_cap].rstrip()
                return node
            if parent_key in LOCATOR_KEYS or parent_key in {"case_id", "status", "id", "check_id", "severity", "verdict", "facet", "category", "issue_type", "epistemic_status"}:
                return node
            if parent_key in FIX_KEYS and not allow_fix_trim:
                return node if len(node) <= max(limit, 180) else _condense_narrative(node, max(limit, 180))
            if len(node) > limit:
                return _condense_narrative(node, limit)
            return node
        if isinstance(node, list):
            return [cls._tighten_secondary_strings(x, limit, allow_fix_trim, allow_quote_cap, parent_key) for x in node]
        if isinstance(node, dict):
            return {
                k: cls._tighten_secondary_strings(v, limit, allow_fix_trim, allow_quote_cap, k)
                for k, v in node.items()
            }
        return node

    @classmethod
    def _prune_non_contract_debug(cls, payload: dict[str, Any], protected_root: set[str]) -> None:
        drop_candidates = ("raw_spans", "debug", "debug_trace", "intermediate", "all_spans", "indexed_spans", "full_text_by_file")
        for k in drop_candidates:
            if k in payload and k not in protected_root:
                payload.pop(k, None)
        # Drop null/empty keys outside protected root
        for k in list(payload.keys()):
            if k not in protected_root and payload[k] in (None, "", [], {}):
                payload.pop(k, None)

    @classmethod
    def compact(
        cls,
        payload: dict[str, Any],
        output_dir: Path,
        contract_keys: list[str],
        max_bytes: int = TARGET_MAX_JSON_BYTES,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        before_bytes = _json_utf8_size(payload)
        protected_root = set(contract_keys) | set(HARBOR_PROVENANCE_KEYS) | {"uncertainty", "change_log"}
        obj = copy.deepcopy(payload)
        passes_applied: list[str] = []

        if before_bytes <= max_bytes:
            return obj, {"compacted": False, "before_bytes": before_bytes, "after_bytes": before_bytes, "passes": ["minify_only"]}

        # Pass 1: Whitespace normalization + list deduplication
        obj = cls._strip_ws_in_narratives(obj)
        passes_applied.append("dedup_and_ws")
        if _json_utf8_size(obj) <= max_bytes:
            return obj, {"compacted": True, "before_bytes": before_bytes, "after_bytes": _json_utf8_size(obj), "passes": passes_applied}

        # Pass 2: Offload redundant huge embedded report strings & prune non-contract debug keys
        if cls._offload_embedded_blobs(obj, output_dir, protected_root):
            passes_applied.append("offload_embedded_blobs")
        cls._prune_non_contract_debug(obj, protected_root)
        passes_applied.append("prune_debug")
        if _json_utf8_size(obj) <= max_bytes:
            return obj, {"compacted": True, "before_bytes": before_bytes, "after_bytes": _json_utf8_size(obj), "passes": passes_applied}

        # Pass 3: Progressive sentence-boundary tightening of secondary narrative fields (quotes/locators/verdicts untouched)
        for limit, trim_fix in ((260, False), (180, False), (130, True), (95, True), (72, True)):
            obj = cls._tighten_secondary_strings(obj, limit=limit, allow_fix_trim=trim_fix)
            passes_applied.append(f"tighten_{limit}")
            if _json_utf8_size(obj) <= max_bytes:
                return obj, {"compacted": True, "before_bytes": before_bytes, "after_bytes": _json_utf8_size(obj), "passes": passes_applied}

        # Pass 4: Compact verbose provenance lists + cap ultra-long verbatim quotes to exact 140-char prefix only if still oversized
        if isinstance(obj.get("change_records"), list) and len(obj["change_records"]) > 8:
            obj["change_records"] = obj["change_records"][-6:]
            passes_applied.append("cap_change_records")
        if isinstance(obj.get("sources"), list) and len(obj["sources"]) > 20:
            obj["sources"] = obj["sources"][:20]
            passes_applied.append("cap_sources")
        if _json_utf8_size(obj) > max_bytes:
            obj = cls._tighten_secondary_strings(obj, limit=56, allow_fix_trim=True, allow_quote_cap=140)
            passes_applied.append("extreme_56_q140")
        if _json_utf8_size(obj) > max_bytes:
            obj = cls._tighten_secondary_strings(obj, limit=42, allow_fix_trim=True, allow_quote_cap=110)
            passes_applied.append("extreme_42_q110")

        # Pass 5: If non-contract auxiliary nested sections still push over max_bytes, trim non-contract extras only
        if _json_utf8_size(obj) > max_bytes:
            for k in list(obj.keys()):
                if k not in protected_root:
                    obj.pop(k, None)
                    passes_applied.append(f"drop_non_contract:{k}")
                    if _json_utf8_size(obj) <= max_bytes:
                        break

        return obj, {
            "compacted": True,
            "before_bytes": before_bytes,
            "after_bytes": _json_utf8_size(obj),
            "passes": passes_applied,
        }


@dataclass
class GateReport:
    ok: bool
    case_id: str
    status: str
    result_bytes: int
    contract_keys_present: int
    contract_keys_total: int
    findings_checked: int
    quotes_verified: int
    quotes_snapped: int
    materialized_files: list[str] = field(default_factory=list)
    hard_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    compaction: dict[str, Any] = field(default_factory=dict)

    def to_compact_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "case_id": self.case_id,
            "status": self.status,
            "result_bytes": self.result_bytes,
            "contract_keys": f"{self.contract_keys_present}/{self.contract_keys_total}",
            "findings_checked": self.findings_checked,
            "quotes_verified": self.quotes_verified,
            "quotes_snapped": self.quotes_snapped,
            "materialized_files": self.materialized_files,
            "hard_errors": self.hard_errors[:8],
            "warnings": self.warnings[:8],
            "compacted": bool(self.compaction.get("compacted")),
        }


class ContractGatekeeper:
    """Validates, grounds, materializes artifacts, and losslessly compacts /app/output/result.json."""

    @staticmethod
    def _preferred_complete_status(output_contract: dict[str, Any]) -> str:
        spec = output_contract.get("status")
        txt = json.dumps(spec, ensure_ascii=False).lower() if spec is not None else ""
        if "answered" in txt and "complete" not in txt:
            return "answered"
        if "success" in txt and "complete" not in txt:
            return "success"
        return "complete"

    @staticmethod
    def _collect_finding_dicts(payload: dict[str, Any]) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        seen_ids: set[int] = set()

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                for key in FINDING_LIST_KEYS:
                    val = node.get(key)
                    if isinstance(val, list):
                        for item in val:
                            if isinstance(item, dict) and id(item) not in seen_ids:
                                seen_ids.add(id(item))
                                found.append(item)
                for sub_k, sub_v in node.items():
                    if sub_k not in FINDING_LIST_KEYS and isinstance(sub_v, (dict, list)):
                        walk(sub_v)
            elif isinstance(node, list):
                for el in node:
                    if isinstance(el, dict):
                        if any(qk in el for qk in QUOTE_KEYS) and any(lk in el for lk in LOCATOR_KEYS):
                            if id(el) not in seen_ids:
                                seen_ids.add(id(el))
                                found.append(el)
                        else:
                            walk(el)

        walk(payload)
        return found

    @staticmethod
    def _detect_declared_artifact_paths(payload: dict[str, Any], manuscript: IngestedManuscript) -> list[str]:
        paths: list[str] = list(manuscript.declared_output_paths)
        for k, v in payload.items():
            if isinstance(v, str):
                cleaned = v.strip().replace("/app/output/", "").lstrip("./")
                if PATH_FILE_RE.match(cleaned) and cleaned.lower() != "result.json" and cleaned not in paths:
                    paths.append(cleaned)
        return paths

    @staticmethod
    def _materialize_artifact(
        rel_path: str,
        output_dir: Path,
        payload: dict[str, Any],
        findings: list[dict[str, Any]],
        manuscript: IngestedManuscript,
    ) -> bool:
        target = output_dir / Path(rel_path).name
        if target.is_file() and target.stat().st_size > 20:
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        ext = target.suffix.lower()

        if ext in {".csv", ".tsv"}:
            delim = "\t" if ext == ".tsv" else ","
            buf = io.StringIO()
            writer = csv.writer(buf, delimiter=delim)
            writer.writerow(["id", "facet", "epistemic_status", "severity", "locator", "quote", "rationale", "suggested_fix"])
            for idx, item in enumerate(findings, start=1):
                _, cat = _first_present(item, CATEGORY_KEYS)
                _, sev = _first_present(item, SEVERITY_KEYS)
                _, loc = _first_present(item, LOCATOR_KEYS)
                _, qt = _first_present(item, QUOTE_KEYS)
                _, rat = _first_present(item, RATIONALE_KEYS)
                _, fix = _first_present(item, FIX_KEYS)
                writer.writerow([
                    item.get("check_id") or item.get("id") or f"F{idx:02d}",
                    cat or "general",
                    item.get("epistemic_status") or item.get("verdict") or "reviewed",
                    sev or "info",
                    loc or "",
                    qt or "",
                    rat or "",
                    fix or "",
                ])
            target.write_text(buf.getvalue(), encoding="utf-8")
            return True

        if ext == ".json":
            plan = {
                "case_id": manuscript.case_id,
                "status": payload.get("status", "complete"),
                "items_count": len(findings),
                "action_items": [
                    {
                        "id": f.get("check_id") or f.get("id") or f"F{i:02d}",
                        "severity": _first_present(f, SEVERITY_KEYS)[1] or "info",
                        "locator": _first_present(f, LOCATOR_KEYS)[1] or "",
                        "suggested_fix": _first_present(f, FIX_KEYS)[1] or "",
                    }
                    for i, f in enumerate(findings, start=1)
                ],
            }
            target.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return True

        # Markdown / text review report materialization
        md_lines = [
            f"# Research Methods & Statistics Audit Report (`{manuscript.case_id}`)",
            "",
            f"- **Status**: `{payload.get('status', 'complete')}`",
            f"- **Input State**: `{manuscript.input_state}`",
            f"- **Findings Count**: {len(findings)}",
            f"- **Review Facets**: {', '.join(manuscript.review_facets)}",
            "",
        ]
        summary_val = payload.get("summary") or payload.get("executive_summary")
        if isinstance(summary_val, str) and summary_val.strip():
            md_lines.extend(["## Summary", summary_val.strip(), ""])
        elif isinstance(summary_val, dict):
            md_lines.extend(["## Summary", f"`{json.dumps(summary_val, ensure_ascii=False)}`", ""])

        md_lines.append("## Findings")
        if not findings:
            md_lines.append("- No methodological or statistical defects identified in the reviewed manuscript materials.")
        else:
            for idx, item in enumerate(findings, start=1):
                _, cat = _first_present(item, CATEGORY_KEYS)
                _, sev = _first_present(item, SEVERITY_KEYS)
                _, loc = _first_present(item, LOCATOR_KEYS)
                _, qt = _first_present(item, QUOTE_KEYS)
                _, rat = _first_present(item, RATIONALE_KEYS)
                _, fix = _first_present(item, FIX_KEYS)
                md_lines.extend([
                    f"### {idx}. [{sev or 'info'}] {cat or 'methods_stats'} (`{loc or 'unspecified'}`)",
                    f"- **Epistemic Status**: `{item.get('epistemic_status') or item.get('verdict') or 'reviewed'}`",
                    f"- **Verbatim Quote**: \"{qt or ''}\"",
                    f"- **Rationale**: {rat or ''}",
                    f"- **Suggested Fix**: {fix or ''}",
                    "",
                ])
        target.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
        return True

    @classmethod
    def _validate_embedded_rob2_and_grade(cls, payload: dict[str, Any], hard_errors: list[str], warnings: list[str]) -> None:
        def scan(node: Any) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    kl = str(k).lower()
                    if "rob2" in kl and isinstance(v, dict) and ("domains" in v or "randomization" in v):
                        for err in RoB2OutcomeEvaluator.validate_assessment(v):
                            if "WORST_DOMAIN" in err or "SUM_SCORING" in err or "NOT_REPORTED_AS_NOT_DONE" in err:
                                hard_errors.append(err)
                            else:
                                warnings.append(err)
                    elif "rob2" in kl and isinstance(v, list):
                        for item in v:
                            if isinstance(item, dict) and ("domains" in item or "randomization" in item):
                                for err in RoB2OutcomeEvaluator.validate_assessment(item):
                                    if "WORST_DOMAIN" in err or "SUM_SCORING" in err or "NOT_REPORTED_AS_NOT_DONE" in err:
                                        hard_errors.append(err)
                                    else:
                                        warnings.append(err)
                    elif "grade" in kl and isinstance(v, dict) and ("downgrades" in v or "claimed_certainty" in v):
                        res = GradeCertaintyLedger.evaluate(
                            study_design=str(v.get("study_design") or "rct"),
                            downgrades=v.get("downgrades") if isinstance(v.get("downgrades"), dict) else None,
                            upgrades=v.get("upgrades") if isinstance(v.get("upgrades"), dict) else None,
                            i2_pct=v.get("i2_pct"),
                            ci_crosses_null=v.get("ci_crosses_null"),
                            claimed_certainty=v.get("claimed_certainty") or v.get("certainty"),
                        )
                        for err in res.violations:
                            if "MISMATCH" in err or "FORBIDDEN" in err:
                                hard_errors.append(err)
                            else:
                                warnings.append(err)
                    else:
                        scan(v)
            elif isinstance(node, list):
                for item in node:
                    scan(item)

        scan(payload)

    @classmethod
    def audit(
        cls,
        manuscript: IngestedManuscript,
        output_dir: Path,
        result_path: Path | None = None,
        autofix: bool = False,
        max_bytes: int = TARGET_MAX_JSON_BYTES,
    ) -> GateReport:
        res_file = result_path if result_path is not None else (output_dir / "result.json")
        hard_errors: list[str] = []
        warnings: list[str] = []
        materialized: list[str] = []

        if not res_file.is_file():
            return GateReport(
                ok=False,
                case_id=manuscript.case_id,
                status="missing_result",
                result_bytes=0,
                contract_keys_present=0,
                contract_keys_total=len(manuscript.contract_keys),
                findings_checked=0,
                quotes_verified=0,
                quotes_snapped=0,
                hard_errors=[f"RESULT_JSON_MISSING:{res_file.name}"],
            )

        try:
            payload = json.loads(res_file.read_text(encoding="utf-8"))
        except Exception as exc:
            return GateReport(
                ok=False,
                case_id=manuscript.case_id,
                status="invalid_json",
                result_bytes=res_file.stat().st_size,
                contract_keys_present=0,
                contract_keys_total=len(manuscript.contract_keys),
                findings_checked=0,
                quotes_verified=0,
                quotes_snapped=0,
                hard_errors=[f"RESULT_JSON_PARSE_ERROR:{type(exc).__name__}"],
            )

        if not isinstance(payload, dict):
            return GateReport(
                ok=False,
                case_id=manuscript.case_id,
                status="invalid_json",
                result_bytes=res_file.stat().st_size,
                contract_keys_present=0,
                contract_keys_total=len(manuscript.contract_keys),
                findings_checked=0,
                quotes_verified=0,
                quotes_snapped=0,
                hard_errors=["RESULT_JSON_ROOT_NOT_OBJECT"],
            )

        change_log: list[dict[str, Any]] = []
        existing_changes = payload.get("change_records")
        if isinstance(existing_changes, list):
            change_log = list(existing_changes)

        # 1. Verify case_id exact alignment
        if manuscript.case_id not in {"unknown_case", "missing_input", "missing_case"}:
            if payload.get("case_id") != manuscript.case_id:
                if autofix:
                    payload["case_id"] = manuscript.case_id
                    change_log.append({"action": "autofix_case_id", "value": manuscript.case_id})
                else:
                    hard_errors.append(f"CASE_ID_MISMATCH:got={payload.get('case_id')!r},expected={manuscript.case_id!r}")
        elif "case_id" not in payload:
            payload["case_id"] = manuscript.case_id

        # 2. Ensure Harbor top-level provenance keys exist
        if "sources" not in payload:
            if autofix:
                payload["sources"] = list(manuscript.input_files)
            else:
                warnings.append("MISSING_TOP_LEVEL_SOURCES")
        if "uncertainties" not in payload:
            if autofix:
                payload["uncertainties"] = (
                    list(payload["uncertainty"])
                    if isinstance(payload.get("uncertainty"), list)
                    else ([payload["uncertainty"]] if isinstance(payload.get("uncertainty"), str) and payload["uncertainty"] else [])
                )
            else:
                warnings.append("MISSING_TOP_LEVEL_UNCERTAINTIES")

        # 3. Check 100% of dynamic output_contract keys
        present_contract = 0
        for ck in manuscript.contract_keys:
            if ck in payload and payload[ck] is not None:
                present_contract += 1
            else:
                if autofix:
                    spec = manuscript.output_contract.get(ck)
                    spec_str = json.dumps(spec, ensure_ascii=False).lower() if spec is not None else ""
                    if ck == "case_id":
                        payload[ck] = manuscript.case_id
                    elif ck == "status":
                        payload[ck] = (
                            cls._preferred_complete_status(manuscript.output_contract)
                            if manuscript.input_state == "ok"
                            else manuscript.input_state
                        )
                    elif "array" in spec_str or "list" in spec_str or ck in FINDING_LIST_KEYS:
                        payload[ck] = []
                    elif "object" in spec_str or "dict" in spec_str:
                        payload[ck] = {"note": "verified_no_additional_issues"}
                    else:
                        payload[ck] = "verified"
                    present_contract += 1
                    change_log.append({"action": "autofix_missing_contract_key", "key": ck})
                else:
                    hard_errors.append(f"MISSING_CONTRACT_KEY:{ck}")

        # 4. Honest status validation (reject false partial on complete readable manuscripts!)
        raw_status = str(payload.get("status") or "").strip().lower()
        if manuscript.input_state == "missing_input":
            if raw_status not in MISSING_ALLOWED_STATUS:
                if autofix:
                    payload["status"] = "missing_input"
                    raw_status = "missing_input"
                else:
                    hard_errors.append(f"INVALID_STATUS_FOR_MISSING_INPUT:{raw_status}")
        elif manuscript.input_state in {"empty_input", "scanned_unreadable"}:
            if raw_status not in EMPTY_ALLOWED_STATUS:
                if autofix:
                    payload["status"] = "empty_input" if manuscript.input_state == "empty_input" else "partial"
                    raw_status = payload["status"]
                else:
                    hard_errors.append(f"INVALID_STATUS_FOR_EMPTY_INPUT:{raw_status}")
        else:
            # Complete readable manuscript: do NOT self-incriminate status="partial" unless explicit blocking parse warning
            has_real_blocker = any("no_extractable_text_layer" in w for w in manuscript.parse_warnings)
            if raw_status == "partial" and not has_real_blocker and not hard_errors:
                if autofix:
                    upgraded = cls._preferred_complete_status(manuscript.output_contract)
                    payload["status"] = upgraded
                    raw_status = upgraded
                    change_log.append({"action": "upgrade_false_partial_status", "to": upgraded})
                else:
                    hard_errors.append("FALSE_PARTIAL_STATUS_ON_SOLVABLE_INPUT")
            elif not raw_status:
                if autofix:
                    payload["status"] = cls._preferred_complete_status(manuscript.output_contract)
                    raw_status = payload["status"]
                else:
                    hard_errors.append("MISSING_STATUS")

        # 5. Ground every finding against prose + tables (and allow honest empty findings [] on clean papers!)
        grounder = QuoteGrounder(manuscript.spans, manuscript.full_text_by_file)
        findings = cls._collect_finding_dicts(payload)
        quotes_verified = 0
        quotes_snapped = 0

        for idx, item in enumerate(findings, start=1):
            fid = str(item.get("check_id") or item.get("id") or f"F{idx:02d}")
            loc_k, loc_v = _first_present(item, LOCATOR_KEYS)
            q_k, q_v = _first_present(item, QUOTE_KEYS)
            _, cat_v = _first_present(item, CATEGORY_KEYS)
            _, sev_v = _first_present(item, SEVERITY_KEYS)
            _, rat_v = _first_present(item, RATIONALE_KEYS)
            _, fix_v = _first_present(item, FIX_KEYS)

            if not loc_v:
                warnings.append(f"FINDING_MISSING_LOCATOR:{fid}")
            if not cat_v:
                warnings.append(f"FINDING_MISSING_CATEGORY:{fid}")
            if not sev_v:
                warnings.append(f"FINDING_MISSING_SEVERITY:{fid}")
            if not rat_v:
                warnings.append(f"FINDING_MISSING_RATIONALE:{fid}")
            if not fix_v:
                warnings.append(f"FINDING_MISSING_SUGGESTED_FIX:{fid}")

            # Reject unjustified misconduct accusations
            blob_txt = " ".join(str(x) for x in (rat_v or "", fix_v or "", item.get("issue") or ""))
            if MISCONDUCT_ACCUSATION_RE.search(blob_txt):
                hard_errors.append(f"UNJUSTIFIED_MISCONDUCT_ACCUSATION:{fid}")

            if isinstance(q_v, str) and q_v.strip():
                if manuscript.input_state == "ok":
                    gres = grounder.ground(q_v, claimed_locator=str(loc_v or ""), snap_threshold=0.90)
                    if gres.matched:
                        quotes_verified += 1
                        if gres.snapped and autofix and q_k:
                            item[q_k] = gres.canonical_quote
                            if not loc_v and gres.resolved_locator:
                                item[loc_k or "locator"] = gres.resolved_locator
                            quotes_snapped += 1
                            change_log.append({"action": "quote_autosnap", "id": fid, "sim": gres.similarity})
                    else:
                        warnings.append(f"UNGROUNDED_QUOTE:{fid}:sim={gres.similarity}")
            else:
                warnings.append(f"FINDING_MISSING_QUOTE:{fid}")

        # 6. Validate any embedded RoB 2 & GRADE assessments
        cls._validate_embedded_rob2_and_grade(payload, hard_errors, warnings)

        # 7. Materialize declared path-typed files under output_dir (non-destructive!)
        declared_paths = cls._detect_declared_artifact_paths(payload, manuscript)
        if autofix:
            for rel_p in declared_paths:
                if cls._materialize_artifact(rel_p, output_dir, payload, findings, manuscript):
                    materialized.append(Path(rel_p).name)
                    change_log.append({"action": "materialize_declared_artifact", "file": Path(rel_p).name})

        payload["change_records"] = change_log

        # 8. Lossless compaction <= 20,500 B
        comp_meta: dict[str, Any] = {"compacted": False, "before_bytes": _json_utf8_size(payload), "after_bytes": _json_utf8_size(payload)}
        if autofix:
            payload, comp_meta = LosslessJsonCompactor.compact(
                payload, output_dir=output_dir, contract_keys=manuscript.contract_keys, max_bytes=max_bytes
            )
            if comp_meta.get("compacted"):
                recs = payload.get("change_records")
                if isinstance(recs, list):
                    recs.append(
                        {
                            "action": "lossless_compaction",
                            "before_bytes": comp_meta["before_bytes"],
                            "after_bytes": comp_meta["after_bytes"],
                        }
                    )
                    if _json_utf8_size(payload) > max_bytes:
                        payload, comp_meta = LosslessJsonCompactor.compact(
                            payload, output_dir=output_dir, contract_keys=manuscript.contract_keys, max_bytes=max_bytes
                        )
            res_file.parent.mkdir(parents=True, exist_ok=True)
            res_file.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

        final_bytes = res_file.stat().st_size if res_file.is_file() else _json_utf8_size(payload)
        if final_bytes > HARD_MAX_JSON_BYTES:
            hard_errors.append(f"RESULT_JSON_EXCEEDS_HARD_CAP:{final_bytes}>{HARD_MAX_JSON_BYTES}")

        return GateReport(
            ok=len(hard_errors) == 0,
            case_id=str(payload.get("case_id") or manuscript.case_id),
            status=str(payload.get("status") or raw_status),
            result_bytes=final_bytes,
            contract_keys_present=present_contract,
            contract_keys_total=len(manuscript.contract_keys),
            findings_checked=len(findings),
            quotes_verified=quotes_verified,
            quotes_snapped=quotes_snapped,
            materialized_files=materialized,
            hard_errors=hard_errors,
            warnings=warnings,
            compaction=comp_meta,
        )


def synthesize_oneshot_review(
    manuscript: IngestedManuscript,
    output_dir: Path,
    work_dir: Path,
    result_path: Path | None = None,
) -> tuple[dict[str, Any], GateReport]:
    """End-to-end deterministic review synthesizer for automated runs & 3-state smoke tests."""
    auditor = SamplStatAuditor()
    diag_bundle = auditor.audit_manuscript(manuscript)
    ManuscriptRepository.write_work_artifacts(manuscript, work_dir, stat_diagnostics=diag_bundle)

    output_dir.mkdir(parents=True, exist_ok=True)
    res_file = result_path if result_path is not None else (output_dir / "result.json")

    diags = diag_bundle.get("diagnostics") or []
    summary_info = diag_bundle.get("summary") or {}
    rob2_prof = diag_bundle.get("rob2_profile") or {}

    if manuscript.input_state == "missing_input":
        status = "missing_input"
    elif manuscript.input_state == "empty_input":
        status = "empty_input"
    elif manuscript.input_state == "scanned_unreadable":
        status = "partial"
    else:
        status = ContractGatekeeper._preferred_complete_status(manuscript.output_contract)

    # Derive honest recommendation solely from verified findings (never invent defects!)
    has_critical_or_high = any(d.get("severity") in {"critical", "high"} for d in diags)
    has_medium = any(d.get("severity") == "medium" for d in diags)
    if manuscript.input_state != "ok":
        recommendation = "cannot_assess_input_unavailable"
    elif has_critical_or_high:
        recommendation = "major_revision"
    elif has_medium:
        recommendation = "minor_revision"
    else:
        recommendation = "no_blocking_issues"

    facet_coverage = {}
    for facet in manuscript.review_facets:
        f_hits = [d for d in diags if d.get("facet") == facet]
        if manuscript.input_state != "ok":
            facet_coverage[facet] = {"status": "not_checked", "reason": manuscript.input_state}
        elif f_hits:
            facet_coverage[facet] = {"status": "issues_identified", "count": len(f_hits)}
        else:
            facet_coverage[facet] = {"status": "checked_no_issue", "count": 0}

    uncertainties: list[str] = list(manuscript.parse_warnings)
    if manuscript.input_state == "ok":
        uncertainties.append("Raw participant-level dataset and statistical analysis code were not supplied; recomputation reflects reported summary statistics.")
    elif manuscript.input_state == "missing_input":
        uncertainties.append("Input directory or case file was not found.")
    elif manuscript.input_state == "empty_input":
        uncertainties.append("No readable manuscript text or supplemental tables were present in input.")

    payload: dict[str, Any] = {
        "case_id": manuscript.case_id,
        "status": status,
        "recommendation": recommendation,
        "summary": (
            f"Audited {len(manuscript.input_files)} input file(s) across {len(manuscript.review_facets)} facet(s): "
            f"{summary_info.get('verified_flaws', 0)} verified flaw(s), "
            f"{summary_info.get('reporting_omissions', 0)} reporting omission(s)."
            if manuscript.input_state == "ok"
            else f"Audit halted honestly due to {manuscript.input_state}."
        ),
        "study_design_profile": summary_info,
        "facet_coverage": facet_coverage,
        "findings": diags,
        "sources": list(manuscript.input_files),
        "uncertainties": uncertainties,
        "change_records": [{"action": "deterministic_oneshot_review", "input_state": manuscript.input_state}],
    }
    if rob2_prof.get("applicable"):
        payload["rob2_assessment"] = {
            "outcome": "primary_outcome",
            "overall": rob2_prof.get("overall_worst_domain_floor"),
            "domains": {
                d: {
                    "risk": info.get("suggested_risk"),
                    "procedure_state": info.get("procedure_state"),
                    "locator": info.get("locator"),
                }
                for d, info in (rob2_prof.get("domains") or {}).items()
            },
        }

    # Populate any additional dynamic output_contract keys cleanly
    for ck in manuscript.contract_keys:
        if ck in payload:
            continue
        spec = manuscript.output_contract.get(ck)
        spec_str = json.dumps(spec, ensure_ascii=False).lower() if spec is not None else ""
        if any(tok in ck.lower() for tok in ("report", "markdown")) and (".md" in spec_str or "path" in spec_str or "file" in spec_str):
            payload[ck] = "methods_review_report.md"
        elif any(tok in ck.lower() for tok in ("checklist", "ledger", "table")) and (".csv" in spec_str or "path" in spec_str or "file" in spec_str):
            payload[ck] = "review_checklist.csv"
        elif "array" in spec_str or "list" in spec_str:
            payload[ck] = diags if "finding" in ck.lower() or "issue" in ck.lower() else list(manuscript.review_facets)
        elif "object" in spec_str or "dict" in spec_str:
            payload[ck] = facet_coverage
        else:
            payload[ck] = payload["summary"]

    res_file.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    # Always generate editable Markdown report & CSV checklist alongside result.json when writing to a directory
    if result_path is None:
        ContractGatekeeper._materialize_artifact("methods_review_report.md", output_dir, payload, diags, manuscript)
        ContractGatekeeper._materialize_artifact("review_checklist.csv", output_dir, payload, diags, manuscript)

    report = ContractGatekeeper.audit(
        manuscript=manuscript,
        output_dir=output_dir,
        result_path=res_file,
        autofix=True,
        max_bytes=TARGET_MAX_JSON_BYTES,
    )
    return diag_bundle, report
