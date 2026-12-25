"""Offline multi-format manuscript & contract digester for StatReviewFoundry.

Reads actual files inside an input directory without guessing from filenames,
preserves exact source/page/row anchors, and extracts dynamic output_contract
specifications in all four Harbor schema representations.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

def _load_optional_parser(module_name: str) -> Any:
    """Lazy Gate-C optional import guard: avoids cold-start overhead when unused."""
    match module_name:
        case "fitz":
            try:
                import fitz as mod  # type: ignore[import-not-found]
                return mod
            except ImportError:
                return None
        case "pypdf":
            try:
                import pypdf as mod  # type: ignore[import-not-found]
                return mod
            except ImportError:
                return None
        case "docx":
            try:
                import docx as mod  # type: ignore[import-not-found]
                return mod
            except ImportError:
                return None
        case "openpyxl":
            try:
                import openpyxl as mod  # type: ignore[import-not-found]
                return mod
            except ImportError:
                return None
        case _:
            return None


SECTION_CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("abstract", re.compile(r"^(?:#+\s*)?(?:abstract|summary|摘要)\b", re.I)),
    ("introduction", re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:introduction|background|引言|背景)\b", re.I)),
    ("methods", re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:methods?|materials?\s+and\s+methods?|statistical\s+analysis|研究方法|统计分析)\b", re.I)),
    ("results", re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:results?|findings?|结果)\b", re.I)),
    ("discussion", re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:discussion|limitations?|讨论|局限)\b", re.I)),
    ("ethics_governance", re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:ethics|funding|conflict|competing|data\s+availability|acknowledg|伦理|资助|利益冲突|数据可用)\b", re.I)),
    ("references", re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:references?|bibliography|参考文献)\b", re.I)),
)

PLAIN_TEXT_SUFFIXES: frozenset[str] = frozenset({
    ".md", ".txt", ".rst", ".tex", ".bib", ".yaml", ".yml", ".csv", ".tsv", ".json", ".jsonl",
})

SKIP_NAMES: frozenset[str] = frozenset({"case.json", "task.md", "desktop.ini", "thumbs.db", ".ds_store"})


@dataclass(frozen=True, slots=True)
class ContractField:
    """Single declared field from runtime output_contract."""

    key: str
    declared_type: str = "any"
    required: bool = True


@dataclass(frozen=True, slots=True)
class LineAnchor:
    """Immutable verbatim line anchor pointing back to an exact source location."""

    anchor_id: str
    source_file: str
    locus: str
    section_tag: str
    text: str

    def format_line(self) -> str:
        return f"[{self.anchor_id}] ({self.source_file}:{self.locus} | {self.section_tag}) {self.text}"


@dataclass(frozen=True, slots=True)
class FileParseNote:
    """Honest provenance ledger for every discovered input file."""

    rel_path: str
    role: str
    parser_used: str
    units_indexed: int
    status: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class DigestedCorpus:
    """Complete offline digestion bundle for a single evaluation case."""

    case_id: str
    case_payload: dict[str, Any]
    task_markdown: str
    contract_raw: Any
    contract_fields: tuple[ContractField, ...]
    declared_facets: tuple[str, ...]
    anchors: tuple[LineAnchor, ...]
    file_notes: tuple[FileParseNote, ...]
    sections_detected: tuple[str, ...]
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def full_corpus_text(self) -> str:
        return "\n".join(a.text for a in self.anchors)

    @property
    def has_substantive_manuscript(self) -> bool:
        return sum(len(a.text.strip()) for a in self.anchors) >= 40


def extract_contract_fields(case_payload: dict[str, Any]) -> tuple[ContractField, ...]:
    """Extract ordered root keys from any of the four Harbor output_contract forms."""
    raw = case_payload.get("output_contract")
    seen: set[str] = set()
    ordered: list[ContractField] = []

    def _push(name: str, dtype: str = "any", req: bool = True) -> None:
        clean = name.strip()
        if clean and clean not in seen:
            seen.add(clean)
            ordered.append(ContractField(key=clean, declared_type=dtype, required=req))

    match raw:
        case {"properties": dict(props), **rest}:
            req_list = rest.get("required") if isinstance(rest.get("required"), list) else []
            req_set = {str(x) for x in req_list}
            for k, spec in props.items():
                dtype = str(spec.get("type", "any")) if isinstance(spec, dict) else str(spec)
                _push(str(k), dtype, (k in req_set) if req_set else True)
            for k in req_list:
                _push(str(k), "any", True)
        case {"fields": list(items)}:
            for item in items:
                match item:
                    case str(s):
                        _push(s)
                    case dict(d):
                        nm = d.get("name") or d.get("key") or d.get("field")
                        if nm:
                            _push(str(nm), str(d.get("type", "any")), bool(d.get("required", True)))
        case {"fields": dict(fmap)}:
            for k, v in fmap.items():
                _push(str(k), str(v.get("type", "any")) if isinstance(v, dict) else str(v))
        case dict(dmap):
            for k, v in dmap.items():
                dtype = str(v.get("type", "any")) if isinstance(v, dict) else str(v)
                _push(str(k), dtype, True)
        case list(items):
            for item in items:
                match item:
                    case str(s):
                        _push(s)
                    case dict(d):
                        nm = d.get("name") or d.get("key") or d.get("field")
                        if nm:
                            _push(str(nm), str(d.get("type", "any")), bool(d.get("required", True)))
        case _:
            pass

    return tuple(ordered)


def _unwrap_soft_breaks(raw_text: str) -> list[str]:
    """Merge PDF/hard-wrapped lines into clean logical paragraphs without losing sentences."""
    cleaned = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = [ln.strip() for ln in cleaned.split("\n")]
    paragraphs: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            joined = re.sub(r"-\s+(?=[a-z])", "", " ".join(buf))
            joined = re.sub(r"\s{2,}", " ", joined).strip()
            if joined:
                paragraphs.append(joined)
            buf.clear()

    for ln in raw_lines:
        if not ln:
            _flush()
            continue
        is_heading = ln.startswith("#") or any(pat.match(ln) for _, pat in SECTION_CUES)
        is_bullet = bool(re.match(r"^(?:[-*•]|\d+[.)])\s+", ln))
        if is_heading:
            _flush()
            paragraphs.append(ln)
        elif is_bullet and buf:
            _flush()
            buf.append(ln)
        else:
            buf.append(ln)
    _flush()
    return paragraphs


def _infer_section(line: str, current: str) -> str:
    stripped = line.strip()
    is_md_heading = stripped.startswith("#")
    # Structured abstract sublabels ("Methods: A total of...") stay in abstract unless standalone heading
    if not is_md_heading and current == "abstract" and ":" in stripped[:28] and len(stripped) > 45:
        return current
    if not is_md_heading and len(stripped) > 65:
        return current
    for tag, pat in SECTION_CUES:
        if pat.match(stripped):
            return tag
    return current


class ManuscriptDigester:
    """Stateless-by-default multi-format offline digester for research manuscripts."""

    def __init__(self, max_files: int = 80, max_text_bytes: int = 2_000_000) -> None:
        self.max_files = max_files
        self.max_text_bytes = max_text_bytes

    def digest_directory(self, input_dir: Path) -> DigestedCorpus:
        warnings: list[str] = []
        if not input_dir.is_dir():
            return DigestedCorpus(
                case_id="unknown",
                case_payload={},
                task_markdown="",
                contract_raw=None,
                contract_fields=(),
                declared_facets=(),
                anchors=(),
                file_notes=(),
                sections_detected=(),
                warnings=(f"Input directory not found: {input_dir.name}",),
            )

        case_path = input_dir / "case.json"
        case_payload, case_warn = self._load_json_safe(case_path)
        if case_warn:
            warnings.append(case_warn)

        task_path = input_dir / "task.md"
        task_md = self._read_utf8_safe(task_path) if task_path.is_file() else ""

        case_id = str(
            case_payload.get("case_id")
            or case_payload.get("id")
            or ("unknown" if not case_path.is_file() else "unspecified")
        )
        contract_fields = extract_contract_fields(case_payload)
        declared_facets = self._extract_facets(case_payload, task_md)

        anchors: list[LineAnchor] = []
        file_notes: list[FileParseNote] = []
        seq = 0

        # 1. Inline manuscript fields inside case.json (if any)
        inline_keys = ("manuscript_text", "paper_text", "manuscript", "document_text", "source_text", "excerpt")
        for ik in inline_keys:
            val = case_payload.get(ik)
            if isinstance(val, str) and len(val.strip()) >= 20:
                sec = "body"
                paras = _unwrap_soft_breaks(val)
                for idx, para in enumerate(paras, 1):
                    sec = _infer_section(para, sec)
                    seq += 1
                    anchors.append(LineAnchor(f"A{seq:03d}", "case.json", f"{ik}#p{idx:02d}", sec, para))
                file_notes.append(FileParseNote("case.json", f"inline:{ik}", "json_inline", len(paras), "parsed"))

        # 2. All companion files under input_dir
        discovered = sorted(
            (p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts),
            key=lambda p: p.relative_to(input_dir).as_posix(),
        )[: self.max_files]

        for fp in discovered:
            rel = fp.relative_to(input_dir).as_posix()
            if fp.name.lower() in SKIP_NAMES:
                continue
            parsed_units, parser_name, status, note = self._parse_single_file(fp)
            if status != "parsed" and note:
                warnings.append(f"{rel}: {note}")
            sec = "table" if fp.suffix.lower() in {".csv", ".tsv", ".xlsx"} else "body"
            for locus, text in parsed_units:
                sec = _infer_section(text, sec)
                seq += 1
                anchors.append(LineAnchor(f"A{seq:03d}", rel, locus, sec, text))
            role = self._classify_role(rel, parsed_units)
            file_notes.append(FileParseNote(rel, role, parser_name, len(parsed_units), status, note))

        sections = tuple(dict.fromkeys(a.section_tag for a in anchors))
        return DigestedCorpus(
            case_id=case_id,
            case_payload=case_payload,
            task_markdown=task_md,
            contract_raw=case_payload.get("output_contract"),
            contract_fields=contract_fields,
            declared_facets=declared_facets,
            anchors=tuple(anchors),
            file_notes=tuple(file_notes),
            sections_detected=sections,
            warnings=tuple(warnings),
        )

    def digest_case_file(self, case_path: Path) -> DigestedCorpus:
        """Digest starting from a specific case.json path (used by run_skill_safe.py)."""
        if not case_path.is_file():
            return DigestedCorpus(
                case_id="unknown",
                case_payload={},
                task_markdown="",
                contract_raw=None,
                contract_fields=(),
                declared_facets=(),
                anchors=(),
                file_notes=(),
                sections_detected=(),
                warnings=(f"Case file missing: {case_path.name}",),
            )
        if case_path.name.lower() == "case.json":
            return self.digest_directory(case_path.parent)
        payload, warn = self._load_json_safe(case_path)
        warnings = (warn,) if warn else ()
        cid = str(payload.get("case_id") or payload.get("id") or "unknown")
        return DigestedCorpus(
            case_id=cid,
            case_payload=payload,
            task_markdown=str(payload.get("task_instruction") or ""),
            contract_raw=payload.get("output_contract"),
            contract_fields=extract_contract_fields(payload),
            declared_facets=self._extract_facets(payload, ""),
            anchors=(),
            file_notes=(FileParseNote(case_path.name, "case_spec", "json", 0, "parsed"),),
            sections_detected=(),
            warnings=warnings,
        )

    def _load_json_safe(self, path: Path) -> tuple[dict[str, Any], str | None]:
        if not path.is_file():
            return {}, f"Missing {path.name}"
        try:
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
            return (obj, None) if isinstance(obj, dict) else ({}, f"{path.name} root is not a JSON object")
        except Exception as exc:
            return {}, f"Corrupted JSON in {path.name}: {type(exc).__name__}"

    def _read_utf8_safe(self, path: Path) -> str:
        try:
            return path.read_bytes()[: self.max_text_bytes].decode("utf-8-sig", errors="replace")
        except Exception:
            return ""

    def _extract_facets(self, payload: dict[str, Any], task_md: str) -> tuple[str, ...]:
        raw_facets = payload.get("review_facets") or payload.get("facets") or payload.get("dimensions")
        items: list[str] = []
        if isinstance(raw_facets, list):
            for entry in raw_facets:
                match entry:
                    case str(s) if s.strip():
                        items.append(s.strip())
                    case dict(d):
                        lbl = d.get("name") or d.get("id") or d.get("facet")
                        if lbl:
                            items.append(str(lbl).strip())
        if not items:
            items = [
                "study_design",
                "variable_definition",
                "statistical_methods",
                "sample_size_and_power",
                "results_reporting",
            ]
        return tuple(dict.fromkeys(items))

    def _parse_single_file(self, fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
        ext = fp.suffix.lower()
        dispatch: dict[str, Callable[[Path], tuple[list[tuple[str, str]], str, str, str]]] = {
            ".pdf": self._parse_pdf,
            ".docx": self._parse_docx,
            ".xlsx": self._parse_xlsx,
            ".csv": lambda p: self._parse_delimited(p, ","),
            ".tsv": lambda p: self._parse_delimited(p, "\t"),
            ".json": self._parse_json_material,
            ".jsonl": self._parse_jsonl_material,
        }
        handler = dispatch.get(ext)
        if handler is not None:
            return handler(fp)
        if ext in PLAIN_TEXT_SUFFIXES:
            txt = self._read_utf8_safe(fp)
            paras = _unwrap_soft_breaks(txt)
            units = [(f"p{idx:03d}", para) for idx, para in enumerate(paras, 1)]
            return units, "utf8_text", ("parsed" if units else "empty"), ("" if units else "Empty text file")
        return [], "unsupported_binary", "skipped", f"Unsupported non-text file extension ({ext or 'none'})"

    def _parse_pdf(self, fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
        units: list[tuple[str, str]] = []
        pymupdf_mod = _load_optional_parser("fitz")
        if pymupdf_mod is not None:
            try:
                doc = pymupdf_mod.open(str(fp))
                for pno in range(len(doc)):
                    page_txt = doc[pno].get_text("text") or ""
                    for idx, para in enumerate(_unwrap_soft_breaks(page_txt), 1):
                        units.append((f"p{pno + 1:02d}#{idx:02d}", para))
                doc.close()
                if units:
                    return units, "pymupdf", "parsed", ""
                return [], "pymupdf", "unreadable_scan", "PDF contains no extractable text layer (scanned image PDF)"
            except Exception as exc:
                return [], "pymupdf", "parse_error", f"PyMuPDF failed: {type(exc).__name__}"

        pypdf_mod = _load_optional_parser("pypdf")
        if pypdf_mod is not None:
            try:
                reader = pypdf_mod.PdfReader(str(fp))
                for pno, page in enumerate(reader.pages, 1):
                    page_txt = page.extract_text() or ""
                    for idx, para in enumerate(_unwrap_soft_breaks(page_txt), 1):
                        units.append((f"p{pno:02d}#{idx:02d}", para))
                if units:
                    return units, "pypdf", "parsed", ""
                return [], "pypdf", "unreadable_scan", "PDF contains no extractable text layer"
            except Exception as exc:
                return [], "pypdf", "parse_error", f"pypdf failed: {type(exc).__name__}"

        return [], "none", "parser_unavailable", "Neither PyMuPDF (fitz) nor pypdf is installed offline"

    def _parse_docx(self, fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
        docx_mod = _load_optional_parser("docx")
        if docx_mod is None:
            return [], "none", "parser_unavailable", "python-docx is not installed offline"
        try:
            doc = docx_mod.Document(str(fp))
            units: list[tuple[str, str]] = []
            for idx, para in enumerate(doc.paragraphs, 1):
                txt = re.sub(r"\s+", " ", para.text).strip()
                if txt:
                    units.append((f"para{idx:03d}", txt))
            for tidx, tbl in enumerate(doc.tables, 1):
                for ridx, row in enumerate(tbl.rows, 1):
                    cells = " | ".join(re.sub(r"\s+", " ", c.text).strip() for c in row.cells)
                    if cells.strip(" |"):
                        units.append((f"tbl{tidx}r{ridx:02d}", cells))
            return units, "python_docx", ("parsed" if units else "empty"), ""
        except Exception as exc:
            return [], "python_docx", "parse_error", f"docx parse error: {type(exc).__name__}"

    def _parse_xlsx(self, fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
        openpyxl_mod = _load_optional_parser("openpyxl")
        if openpyxl_mod is None:
            return [], "none", "parser_unavailable", "openpyxl is not installed offline"
        try:
            wb = openpyxl_mod.load_workbook(str(fp), read_only=True, data_only=True)
            units: list[tuple[str, str]] = []
            for name in wb.sheetnames:
                ws = wb[name]
                for ridx, row in enumerate(ws.iter_rows(values_only=True), 1):
                    vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                    if vals:
                        units.append((f"{name}!r{ridx:03d}", " | ".join(vals)))
            wb.close()
            return units, "openpyxl", ("parsed" if units else "empty"), ""
        except Exception as exc:
            return [], "openpyxl", "parse_error", f"xlsx parse error: {type(exc).__name__}"

    def _parse_delimited(self, fp: Path, delim: str) -> tuple[list[tuple[str, str]], str, str, str]:
        raw = self._read_utf8_safe(fp)
        if not raw.strip():
            return [], "csv_stdlib", "empty", "Empty tabular file"
        reader = list(csv.reader(io.StringIO(raw), delimiter=delim))
        if not reader:
            return [], "csv_stdlib", "empty", "No rows in table"
        header = [c.strip() for c in reader[0]]
        units: list[tuple[str, str]] = [("header", " | ".join(header))]
        for ridx, row in enumerate(reader[1:], 1):
            if not any(cell.strip() for cell in row):
                continue
            pairs = [f"{header[i] if i < len(header) else f'col{i+1}'}={cell.strip()}" for i, cell in enumerate(row)]
            units.append((f"r{ridx:03d}", "; ".join(pairs)))
        return units, "csv_stdlib", "parsed", ""

    def _parse_json_material(self, fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
        obj, warn = self._load_json_safe(fp)
        if warn:
            # Might be a JSON array (e.g., references list or sections list)
            try:
                arr = json.loads(self._read_utf8_safe(fp))
            except Exception:
                return [], "json_stdlib", "parse_error", warn
            if isinstance(arr, list):
                units = [(f"item{i:03d}", json.dumps(el, ensure_ascii=False)[:800]) for i, el in enumerate(arr, 1)]
                return units, "json_stdlib", "parsed", ""
            return [], "json_stdlib", "parse_error", warn
        units: list[tuple[str, str]] = []
        for key, val in obj.items():
            if isinstance(val, str) and val.strip():
                for idx, para in enumerate(_unwrap_soft_breaks(val), 1):
                    units.append((f"{key}#{idx:02d}", para))
            elif isinstance(val, (list, dict)):
                units.append((str(key), json.dumps(val, ensure_ascii=False)[:1000]))
        return units, "json_stdlib", ("parsed" if units else "empty"), ""

    def _parse_jsonl_material(self, fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
        units: list[tuple[str, str]] = []
        for idx, line in enumerate(self._read_utf8_safe(fp).splitlines(), 1):
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
                if isinstance(rec, dict):
                    txt = str(rec.get("text") or rec.get("content") or json.dumps(rec, ensure_ascii=False)[:600])
                else:
                    txt = str(rec)[:600]
            except Exception:
                txt = s[:600]
            units.append((f"ln{idx:03d}", txt))
        return units, "jsonl_stdlib", ("parsed" if units else "empty"), ""

    @staticmethod
    def _classify_role(rel_path: str, units: Iterable[tuple[str, str]]) -> str:
        sample = " ".join(txt for _, txt in list(units)[:6]).lower()
        if any(k in sample for k in ("randomized", "methods", "abstract", "p =", "p <", "confidence interval", "methods")):
            return "manuscript_body"
        if any(k in sample for k in ("doi", "et al", "journal", "pmid", "vol.")):
            return "references_or_bib"
        if rel_path.lower().endswith((".csv", ".tsv", ".xlsx")):
            return "summary_table"
        return "supporting_material"
