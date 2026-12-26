"""Multi-format offline manuscript ingestion and dynamic output_contract parser.

All optional third-party document parsers (fitz/pymupdf, pypdf, docx, openpyxl,
lxml) are lazily imported inside try...except ImportError blocks so the engine
operates cleanly in bare standard-library containers.
"""

from __future__ import annotations

import csv
import importlib
import io
import json
import re
from pathlib import Path
from typing import Any

from .types_spec import CaseCorpus, ContractSpec, FileAuditEntry, SourceSpan

TEXT_EXTENSIONS: frozenset[str] = frozenset({
    ".md", ".txt", ".tex", ".rst", ".bib", ".yaml", ".yml", ".csv", ".tsv", ".json", ".jsonl",
})
METADATA_EXCLUSIONS: frozenset[str] = frozenset({
    "case.json", "task.md", "desktop.ini", "thumbs.db", ".ds_store",
})

HEADING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("abstract", re.compile(r"^(?:#{1,4}\s*)?(?:abstract|summary|摘要)\b", re.I)),
    ("introduction", re.compile(r"^(?:#{1,4}\s*)?(?:\d+\.?\s*)?(?:introduction|background|引言|背景)\b", re.I)),
    ("methods", re.compile(r"^(?:#{1,4}\s*)?(?:\d+\.?\s*)?(?:materials?\s+and\s+methods?|methods?|study\s+design|statistical\s+(?:methods?|analysis)|研究方法|材料与方法|统计分析)\b", re.I)),
    ("results", re.compile(r"^(?:#{1,4}\s*)?(?:\d+\.?\s*)?(?:results?|findings?|实验结果|结果)\b", re.I)),
    ("discussion", re.compile(r"^(?:#{1,4}\s*)?(?:\d+\.?\s*)?(?:discussion|limitations?|conclusion|讨论|局限性?|结论)\b", re.I)),
    ("governance", re.compile(r"^(?:#{1,4}\s*)?(?:\d+\.?\s*)?(?:ethics|funding|conflict|competing|data\s+availability|code\s+availability|acknowledg|伦理|资助|利益冲突|数据可用|代码可用)\b", re.I)),
    ("references", re.compile(r"^(?:#{1,4}\s*)?(?:\d+\.?\s*)?(?:references?|bibliography|参考文献)\b", re.I)),
)


def _try_import(mod_name: str) -> Any:
    """Safely load an optional dependency without crashing in stdlib-only runtimes."""
    try:
        return importlib.import_module(mod_name)
    except ImportError:
        return None


def _try_fitz() -> Any:
    try:
        import fitz  # type: ignore[import-not-found]
        return fitz
    except ImportError:
        return None


def _try_pypdf() -> Any:
    try:
        import pypdf  # type: ignore[import-not-found]
        return pypdf
    except ImportError:
        return None


def _try_docx() -> Any:
    try:
        import docx  # type: ignore[import-not-found]
        return docx
    except ImportError:
        return None


def _try_openpyxl() -> Any:
    try:
        import openpyxl  # type: ignore[import-not-found]
        return openpyxl
    except ImportError:
        return None


def _read_text_limited(fp: Path, max_bytes: int = 2_000_000) -> str:
    try:
        return fp.read_bytes()[:max_bytes].decode("utf-8-sig", errors="replace")
    except OSError:
        return ""


def _read_json_dict(fp: Path) -> tuple[dict[str, Any], str | None]:
    if not fp.is_file():
        return {}, f"未找到 {fp.name}"
    raw = _read_text_limited(fp)
    try:
        parsed = json.loads(raw)
    except Exception as exc:
        return {}, f"{fp.name} JSON 解析失败（{type(exc).__name__}）"
    if not isinstance(parsed, dict):
        return {}, f"{fp.name} 顶层并非 JSON 对象"
    return parsed, None


def parse_output_contract(raw_contract: Any) -> tuple[ContractSpec, ...]:
    """Parse all four Harbor output_contract formats into ordered ContractSpec entries."""
    collected: list[ContractSpec] = []
    seen: set[str] = set()

    def register(name: str, spec_val: Any, required: bool = True) -> None:
        key = str(name or "").strip()
        if not key or key in seen:
            return
        seen.add(key)
        ftype = "any"
        path_target: str | None = None
        enums: tuple[str, ...] = ()
        if isinstance(spec_val, dict):
            ftype = str(spec_val.get("type", "any"))
            if ftype.lower() == "path" and spec_val.get("value"):
                path_target = str(spec_val["value"]).strip()
            raw_enum = spec_val.get("enum")
            if isinstance(raw_enum, list):
                enums = tuple(str(x).strip() for x in raw_enum if str(x).strip())
        elif isinstance(spec_val, str):
            ftype = spec_val.strip() or "any"
            if "|" in ftype:
                enums = tuple(part.strip() for part in ftype.split("|") if part.strip())
        collected.append(ContractSpec(key, ftype, required, path_target, enums))

    if isinstance(raw_contract, dict):
        props = raw_contract.get("properties")
        if isinstance(props, dict):
            req_raw = raw_contract.get("required")
            req_names = [str(x) for x in req_raw] if isinstance(req_raw, list) else []
            req_set = set(req_names)
            for k, v in props.items():
                register(k, v, (k in req_set) if req_set else True)
            for k in req_names:
                register(k, "any", True)
        elif isinstance(raw_contract.get("fields"), dict):
            for k, v in raw_contract["fields"].items():
                register(k, v, True)
        elif isinstance(raw_contract.get("fields"), list):
            for item in raw_contract["fields"]:
                if isinstance(item, str):
                    register(item, "any", True)
                elif isinstance(item, dict):
                    nm = item.get("name") or item.get("key") or item.get("field")
                    if nm:
                        register(str(nm), item, bool(item.get("required", True)))
        else:
            for k, v in raw_contract.items():
                register(k, v, True)
    elif isinstance(raw_contract, list):
        for item in raw_contract:
            if isinstance(item, str):
                register(item, "any", True)
            elif isinstance(item, dict):
                nm = item.get("name") or item.get("key") or item.get("field")
                if nm:
                    register(str(nm), item, bool(item.get("required", True)))

    return tuple(collected)


def _segment_paragraphs(text: str) -> list[str]:
    """Rejoin soft line-breaks into logical paragraphs while preserving headings and list items."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs: list[str] = []
    chunk: list[str] = []

    def commit() -> None:
        if not chunk:
            return
        merged = re.sub(r"-\s+(?=[a-z])", "", " ".join(chunk))
        merged = re.sub(r"\s{2,}", " ", merged).strip()
        if merged:
            paragraphs.append(merged)
        chunk.clear()

    for line in normalized.split("\n"):
        trimmed = line.strip()
        if not trimmed:
            commit()
            continue
        is_head = trimmed.startswith("#") or (
            len(trimmed) <= 72 and any(rx.match(trimmed) for _, rx in HEADING_PATTERNS)
        )
        is_list = bool(re.match(r"^(?:[-*•▪]|\d+[.)])\s+", trimmed))
        if is_head:
            commit()
            paragraphs.append(trimmed)
        elif is_list and chunk:
            commit()
            chunk.append(trimmed)
        else:
            chunk.append(trimmed)
    commit()
    return paragraphs


def _update_section_tag(paragraph: str, active: str) -> str:
    head = paragraph.strip()
    is_md = head.startswith("#")
    if not is_md and active == "abstract" and ":" in head[:32] and len(head) > 50:
        return active
    if not is_md and len(head) > 72:
        return active
    for tag, rx in HEADING_PATTERNS:
        if rx.match(head):
            return tag
    return active


def _extract_pdf_units(fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
    fitz_mod = _try_fitz()
    if fitz_mod is not None:
        try:
            doc = fitz_mod.open(str(fp))
            rows: list[tuple[str, str]] = []
            for p_idx in range(len(doc)):
                raw_page = doc[p_idx].get_text("text") or ""
                for s_idx, para in enumerate(_segment_paragraphs(raw_page), 1):
                    rows.append((f"p{p_idx + 1:02d}.s{s_idx:02d}", para))
            doc.close()
            if rows:
                return rows, "pymupdf", "ok", ""
            return [], "pymupdf", "scan_no_text", "PDF 不含可提取文本层（可能为纯扫描影像）"
        except Exception as exc:
            return [], "pymupdf", "error", f"PyMuPDF 解析异常：{type(exc).__name__}"

    pypdf_mod = _try_pypdf()
    if pypdf_mod is not None:
        try:
            reader = pypdf_mod.PdfReader(str(fp))
            rows = []
            for p_idx, page in enumerate(reader.pages, 1):
                raw_page = page.extract_text() or ""
                for s_idx, para in enumerate(_segment_paragraphs(raw_page), 1):
                    rows.append((f"p{p_idx:02d}.s{s_idx:02d}", para))
            if rows:
                return rows, "pypdf", "ok", ""
            return [], "pypdf", "scan_no_text", "PDF 无可提取文本层"
        except Exception as exc:
            return [], "pypdf", "error", f"pypdf 解析异常：{type(exc).__name__}"

    return [], "unavailable", "no_backend", "当前离线环境缺少 PyMuPDF 与 pypdf 后端"


def _extract_docx_units(fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
    docx_mod = _try_docx()
    if docx_mod is None:
        return [], "unavailable", "no_backend", "未安装 python-docx"
    try:
        doc = docx_mod.Document(str(fp))
        rows: list[tuple[str, str]] = []
        for idx, para in enumerate(doc.paragraphs, 1):
            cleaned = re.sub(r"\s+", " ", para.text).strip()
            if cleaned:
                rows.append((f"para{idx:03d}", cleaned))
        for t_idx, tbl in enumerate(doc.tables, 1):
            for r_idx, row in enumerate(tbl.rows, 1):
                line = " | ".join(re.sub(r"\s+", " ", c.text).strip() for c in row.cells)
                if line.strip(" |"):
                    rows.append((f"tbl{t_idx}.r{r_idx:02d}", line))
        return rows, "python_docx", ("ok" if rows else "empty"), ("" if rows else "DOCX 无有效正文")
    except Exception as exc:
        return [], "python_docx", "error", f"DOCX 读取失败：{type(exc).__name__}"


def _extract_xlsx_units(fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
    ox_mod = _try_openpyxl()
    if ox_mod is None:
        return [], "unavailable", "no_backend", "未安装 openpyxl"
    try:
        wb = ox_mod.load_workbook(str(fp), read_only=True, data_only=True)
        rows: list[tuple[str, str]] = []
        for sname in wb.sheetnames:
            ws = wb[sname]
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), 1):
                cells = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if cells:
                    rows.append((f"{sname}!r{r_idx:03d}", " | ".join(cells)))
        wb.close()
        return rows, "openpyxl", ("ok" if rows else "empty"), ("" if rows else "工作簿为空")
    except Exception as exc:
        return [], "openpyxl", "error", f"XLSX 读取失败：{type(exc).__name__}"


def _extract_table_units(fp: Path, sep: str) -> tuple[list[tuple[str, str]], str, str, str]:
    raw = _read_text_limited(fp)
    if not raw.strip():
        return [], "csv_stdlib", "empty", "空表格文件"
    parsed = list(csv.reader(io.StringIO(raw), delimiter=sep))
    if not parsed:
        return [], "csv_stdlib", "empty", "无表格行"
    cols = [c.strip() for c in parsed[0]]
    rows: list[tuple[str, str]] = [("header", " | ".join(cols))]
    for r_idx, vals in enumerate(parsed[1:], 1):
        if not any(v.strip() for v in vals):
            continue
        kv = [f"{cols[i] if i < len(cols) else f'col{i + 1}'}={v.strip()}" for i, v in enumerate(vals)]
        rows.append((f"row{r_idx:03d}", "; ".join(kv)))
    return rows, "csv_stdlib", "ok", ""


def _extract_json_file_units(fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
    raw = _read_text_limited(fp)
    if not raw.strip():
        return [], "json_stdlib", "empty", "空 JSON 文件"
    try:
        obj = json.loads(raw)
    except Exception as exc:
        return [], "json_stdlib", "error", f"JSON 文件损坏：{type(exc).__name__}"
    rows: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and v.strip():
                for idx, para in enumerate(_segment_paragraphs(v), 1):
                    rows.append((f"{k}.p{idx:02d}", para))
            elif isinstance(v, (list, dict)):
                rows.append((str(k), json.dumps(v, ensure_ascii=False)[:1000]))
    elif isinstance(obj, list):
        for idx, elem in enumerate(obj, 1):
            rows.append((f"item{idx:03d}", json.dumps(elem, ensure_ascii=False)[:800]))
    return rows, "json_stdlib", ("ok" if rows else "empty"), ""


def _extract_jsonl_units(fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
    rows: list[tuple[str, str]] = []
    for idx, ln in enumerate(_read_text_limited(fp).splitlines(), 1):
        s = ln.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            txt = str(obj.get("text") or obj.get("content") or json.dumps(obj, ensure_ascii=False)[:600]) if isinstance(obj, dict) else str(obj)[:600]
        except Exception:
            txt = s[:600]
        rows.append((f"line{idx:03d}", txt))
    return rows, "jsonl_stdlib", ("ok" if rows else "empty"), ""


def _read_companion_file(fp: Path) -> tuple[list[tuple[str, str]], str, str, str]:
    ext = fp.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_units(fp)
    if ext == ".docx":
        return _extract_docx_units(fp)
    if ext == ".xlsx":
        return _extract_xlsx_units(fp)
    if ext == ".csv":
        return _extract_table_units(fp, ",")
    if ext == ".tsv":
        return _extract_table_units(fp, "\t")
    if ext == ".json":
        return _extract_json_file_units(fp)
    if ext == ".jsonl":
        return _extract_jsonl_units(fp)
    if ext in TEXT_EXTENSIONS:
        paras = _segment_paragraphs(_read_text_limited(fp))
        rows = [(f"p{idx:03d}", p) for idx, p in enumerate(paras, 1)]
        return rows, "utf8_text", ("ok" if rows else "empty"), ("" if rows else "空文本文件")
    return [], "unsupported", "skipped", f"未支持的二进制/未知格式（{ext or '无后缀'}）"


def _guess_material_role(rel_file: str, units: list[tuple[str, str]]) -> str:
    """Infer role strictly from file content rather than assuming filename labels."""
    preview = " ".join(txt for _, txt in units[:8]).lower()
    if any(tok in preview for tok in ("methods", "results", "abstract", "p =", "p <", "95% ci", "研究方法", "统计分析", "置信区间")):
        return "manuscript"
    if any(tok in preview for tok in ("doi:", "et al.", "pmid", "references", "参考文献", "journal of")):
        return "references"
    if Path(rel_file).suffix.lower() in {".csv", ".tsv", ".xlsx"}:
        return "data_table"
    return "supplement"


def _resolve_facets(raw_case: dict[str, Any]) -> tuple[str, ...]:
    src = raw_case.get("review_facets") or raw_case.get("facets") or raw_case.get("check_dimensions")
    names: list[str] = []
    if isinstance(src, list):
        for entry in src:
            if isinstance(entry, str) and entry.strip():
                names.append(entry.strip())
            elif isinstance(entry, dict):
                cand = entry.get("name") or entry.get("id") or entry.get("facet")
                if cand:
                    names.append(str(cand).strip())
    if not names:
        names = [
            "study_design",
            "variable_definition",
            "statistical_methods",
            "sample_size_power",
            "results_reporting",
        ]
    return tuple(dict.fromkeys(names))


def load_case_directory(input_dir: Path, max_files: int = 80) -> CaseCorpus:
    """Ingest /input directory completely without mutating any input file."""
    notices: list[str] = []
    if not input_dir.is_dir():
        return CaseCorpus(
            case_id="unknown",
            raw_case={},
            task_text="",
            raw_contract=None,
            contract_specs=(),
            facets=(),
            spans=(),
            file_entries=(),
            sections_present=(),
            notices=(f"输入目录不存在：{input_dir.name}",),
        )

    raw_case, case_err = _read_json_dict(input_dir / "case.json")
    if case_err:
        notices.append(case_err)

    task_path = input_dir / "task.md"
    task_text = _read_text_limited(task_path) if task_path.is_file() else ""
    case_id = str(raw_case.get("case_id") or raw_case.get("id") or ("unknown" if not (input_dir / "case.json").is_file() else "unspecified"))
    specs = parse_output_contract(raw_case.get("output_contract"))
    facets = _resolve_facets(raw_case)

    spans: list[SourceSpan] = []
    entries: list[FileAuditEntry] = []
    counter = 0

    for inline_field in ("manuscript_text", "paper_text", "manuscript", "document_text", "source_text", "excerpt", "content"):
        val = raw_case.get(inline_field)
        if isinstance(val, str) and len(val.strip()) >= 20:
            sec = "body"
            paras = _segment_paragraphs(val)
            for idx, para in enumerate(paras, 1):
                sec = _update_section_tag(para, sec)
                counter += 1
                spans.append(SourceSpan(f"S{counter:03d}", "case.json", f"{inline_field}.p{idx:02d}", sec, para))
            entries.append(FileAuditEntry("case.json", f"inline:{inline_field}", "json_inline", len(paras), "ok", ""))

    candidates = sorted(
        (p for p in input_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts),
        key=lambda p: p.relative_to(input_dir).as_posix(),
    )[:max_files]

    for fp in candidates:
        rel = fp.relative_to(input_dir).as_posix()
        if fp.name.lower() in METADATA_EXCLUSIONS:
            continue
        units, backend, state, remark = _read_companion_file(fp)
        if state != "ok" and remark:
            notices.append(f"{rel}: {remark}")
        sec = "table" if fp.suffix.lower() in {".csv", ".tsv", ".xlsx"} else "body"
        for loc, txt in units:
            sec = _update_section_tag(txt, sec)
            counter += 1
            spans.append(SourceSpan(f"S{counter:03d}", rel, loc, sec, txt))
        entries.append(FileAuditEntry(rel, _guess_material_role(rel, units), backend, len(units), state, remark))

    sections = tuple(dict.fromkeys(s.section for s in spans))
    return CaseCorpus(
        case_id=case_id,
        raw_case=raw_case,
        task_text=task_text,
        raw_contract=raw_case.get("output_contract"),
        contract_specs=specs,
        facets=facets,
        spans=tuple(spans),
        file_entries=tuple(entries),
        sections_present=sections,
        notices=tuple(notices),
    )


def load_single_case_file(case_path: Path) -> CaseCorpus:
    """Ingest starting from an explicit case.json file path."""
    if not case_path.is_file():
        return CaseCorpus(
            case_id="unknown",
            raw_case={},
            task_text="",
            raw_contract=None,
            contract_specs=(),
            facets=(),
            spans=(),
            file_entries=(),
            sections_present=(),
            notices=(f"案例文件不存在：{case_path.name}",),
        )
    if case_path.name.lower() == "case.json":
        return load_case_directory(case_path.parent)
    raw_case, err = _read_json_dict(case_path)
    notices = (err,) if err else ()
    cid = str(raw_case.get("case_id") or raw_case.get("id") or "unknown")
    return CaseCorpus(
        case_id=cid,
        raw_case=raw_case,
        task_text=str(raw_case.get("task_instruction") or ""),
        raw_contract=raw_case.get("output_contract"),
        contract_specs=parse_output_contract(raw_case.get("output_contract")),
        facets=_resolve_facets(raw_case),
        spans=(),
        file_entries=(FileAuditEntry(case_path.name, "case_spec", "json_stdlib", 0, "ok", ""),),
        sections_present=(),
        notices=notices,
    )


def corpus_has_readable_text(corpus: CaseCorpus) -> bool:
    return sum(len(s.content.strip()) for s in corpus.spans) >= 40
