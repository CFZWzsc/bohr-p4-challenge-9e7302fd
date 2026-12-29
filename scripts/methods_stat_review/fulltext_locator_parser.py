"""Zero-truncation manuscript & supplemental table indexer with prose+table quote grounding."""
from __future__ import annotations

import contextlib
import csv
import difflib
import io
import json
import logging
import re
import warnings
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    try:
        import fitz
    except ImportError:
        fitz = None

    try:
        import pypdf
    except ImportError:
        pypdf = None

    try:
        import pdfplumber
    except ImportError:
        pdfplumber = None

    try:
        import docx
    except ImportError:
        docx = None

    try:
        import openpyxl
    except ImportError:
        openpyxl = None

    try:
        import yaml
    except ImportError:
        yaml = None

    try:
        import pandas
    except ImportError:
        pandas = None

HEADING_CUE_RE = re.compile(
    r"^(?:#{1,6}\s+(.+)|(?:abstract|introduction|background|methods?|materials?\s+and\s+methods?|"
    r"study\s+design|participants?|statistical\s+analysis|outcomes?|results?|discussion|"
    r"limitations?|conclusions?|ethics|funding|declarations?|references?|table\s+\d+|figure\s+\d+|"
    r"摘要|引言|背景|研究方法|材料与方法|研究设计|统计分析|结果|讨论|局限性|结论|伦理声明|参考文献)\b.*)$",
    re.IGNORECASE,
)
WS_COLLAPSE_RE = re.compile(r"\s+")
QUOTE_NORM_RE = re.compile(r"[\u2018\u2019\u201c\u201d`´]")
DASH_NORM_RE = re.compile(r"[\u2010-\u2015\u2212]")
TOKEN_SPLIT_RE = re.compile(r"[a-z0-9.%+-]+|[\u4e00-\u9fff]", re.IGNORECASE)
FILENAME_REF_RE = re.compile(r"\b([A-Za-z0-9][A-Za-z0-9._-]{1,64}\.(?:md|csv|tsv|txt|json))\b")
EMBEDDED_TEXT_KEYS = (
    "manuscript",
    "manuscript_text",
    "paper",
    "paper_text",
    "full_text",
    "article",
    "article_text",
    "text",
    "content",
    "excerpt",
    "sections",
    "paragraphs",
    "documents",
    "materials",
)
SUPPORTED_DATA_EXTS = {
    ".pdf",
    ".md",
    ".txt",
    ".rst",
    ".docx",
    ".csv",
    ".tsv",
    ".xlsx",
    ".json",
    ".yaml",
    ".yml",
}


def _quiet_pdf_loggers() -> None:
    for name in ("pypdf", "pypdf._reader", "pdfminer", "pdfplumber", "fitz"):
        logging.getLogger(name).setLevel(logging.CRITICAL)


def _normalize_for_match(text: str) -> str:
    s = QUOTE_NORM_RE.sub("'", text)
    s = DASH_NORM_RE.sub("-", s)
    s = s.replace("\u00a0", " ").replace("\u200b", "")
    return WS_COLLAPSE_RE.sub(" ", s).strip().lower()


def _tokenize(text: str) -> set[str]:
    return set(TOKEN_SPLIT_RE.findall(_normalize_for_match(text)))


def _read_text_safely(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


@dataclass(frozen=True)
class IndexedSpan:
    span_id: str
    kind: str  # prose | table_header | table_row | table_cell | embedded
    source_file: str
    section: str
    page: int | None
    line_no: int
    locator: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TableRecord:
    table_id: str
    source_file: str
    title: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    row_locators: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "table_id": self.table_id,
            "source_file": self.source_file,
            "title": self.title,
            "headers": list(self.headers),
            "row_count": len(self.rows),
            "rows": [list(r) for r in self.rows],
            "row_locators": list(self.row_locators),
        }


@dataclass(frozen=True)
class GroundingResult:
    matched: bool
    exact: bool
    snapped: bool
    similarity: float
    canonical_quote: str
    resolved_locator: str
    source_kind: str


@dataclass
class IngestedManuscript:
    case_id: str
    input_state: str  # ok | missing_input | empty_input | scanned_unreadable
    case_payload: dict[str, Any] = field(default_factory=dict)
    task_text: str = ""
    output_contract: dict[str, Any] = field(default_factory=dict)
    contract_keys: list[str] = field(default_factory=list)
    review_facets: list[str] = field(default_factory=list)
    declared_output_paths: list[str] = field(default_factory=list)
    input_files: list[str] = field(default_factory=list)
    spans: list[IndexedSpan] = field(default_factory=list)
    tables: list[TableRecord] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)
    full_text_by_file: dict[str, str] = field(default_factory=dict)

    def to_manifest_dict(self, stat_diagnostics: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "input_state": self.input_state,
            "contract_keys": self.contract_keys,
            "output_contract": self.output_contract,
            "review_facets": self.review_facets,
            "declared_output_paths": self.declared_output_paths,
            "input_files": self.input_files,
            "span_count": len(self.spans),
            "table_count": len(self.tables),
            "parse_warnings": self.parse_warnings,
            "spans": [s.to_dict() for s in self.spans],
            "tables": [t.to_dict() for t in self.tables],
            "stat_diagnostics": stat_diagnostics or {},
        }


class QuoteGrounder:
    """Grounded verbatim verifier indexing prose spans, full text, and table rows/cells."""

    def __init__(self, spans: Iterable[IndexedSpan], full_text_by_file: dict[str, str] | None = None) -> None:
        self._spans: list[IndexedSpan] = list(spans)
        self._norm_spans: list[tuple[IndexedSpan, str, set[str]]] = [
            (sp, _normalize_for_match(sp.text), _tokenize(sp.text))
            for sp in self._spans
            if sp.text.strip()
        ]
        self._file_blobs: list[tuple[str, str, str]] = [
            (fname, blob, _normalize_for_match(blob))
            for fname, blob in (full_text_by_file or {}).items()
            if blob.strip()
        ]

    @staticmethod
    def _extract_verbatim_window(raw_source: str, query: str) -> tuple[str, float]:
        q_norm = _normalize_for_match(query)
        s_norm = _normalize_for_match(raw_source)
        if not q_norm or not s_norm:
            return "", 0.0
        if q_norm in s_norm:
            # Map normalized slice back to original raw substring via token anchors
            words = [w for w in re.split(r"\s+", query.strip()) if w]
            if len(words) >= 2:
                pat = r"\s+".join(re.escape(w) for w in words)
                m = re.search(pat, raw_source, re.IGNORECASE)
                if m:
                    return raw_source[m.start() : m.end()], 0.99
            return raw_source.strip(), 0.97

        # Sliding character window around best matching block
        matcher = difflib.SequenceMatcher(None, s_norm, q_norm, autojunk=False)
        best_blk = matcher.find_longest_match(0, len(s_norm), 0, len(q_norm))
        q_len = len(q_norm)
        if best_blk.size == 0:
            ratio = matcher.ratio()
            return raw_source.strip(), ratio

        start_est = max(0, best_blk.a - best_blk.b)
        end_est = min(len(s_norm), start_est + q_len + 12)
        window_norm = s_norm[max(0, start_est - 6) : end_est]
        ratio = difflib.SequenceMatcher(None, window_norm, q_norm, autojunk=False).ratio()
        if ratio < 0.85 and len(s_norm) <= max(280, q_len * 2):
            ratio = max(ratio, difflib.SequenceMatcher(None, s_norm, q_norm, autojunk=False).ratio())

        # Approximate raw span bounds proportionally when whitespace differs slightly
        scale = len(raw_source) / max(len(s_norm), 1)
        r_lo = max(0, int((start_est - 4) * scale))
        r_hi = min(len(raw_source), int((end_est + 4) * scale))
        cand_raw = raw_source[r_lo:r_hi].strip() if (r_hi - r_lo) >= max(8, int(len(query) * 0.7)) else raw_source.strip()
        if len(cand_raw) > max(len(query) + 45, 220):
            cand_raw = raw_source.strip()
        return cand_raw, ratio

    def ground(self, quote: str, claimed_locator: str = "", snap_threshold: float = 0.90) -> GroundingResult:
        raw_q = (quote or "").strip()
        if len(raw_q) < 4:
            return GroundingResult(False, False, False, 0.0, raw_q, claimed_locator, "none")

        # 1. Exact raw substring match across all indexed prose + table spans
        for sp in self._spans:
            if raw_q in sp.text:
                return GroundingResult(True, True, False, 1.0, raw_q, sp.locator, sp.kind)

        # 2. Exact raw substring across concatenated full document text (handles cross-line quotes)
        for fname, raw_blob, _ in self._file_blobs:
            if raw_q in raw_blob:
                return GroundingResult(True, True, False, 1.0, raw_q, claimed_locator or f"{fname}:fulltext", "prose")

        # 3. Normalized exact match across spans and full documents
        q_norm = _normalize_for_match(raw_q)
        for sp, sp_norm, _ in self._norm_spans:
            if q_norm and q_norm in sp_norm:
                snapped_txt, sim = self._extract_verbatim_window(sp.text, raw_q)
                return GroundingResult(True, False, True, round(sim, 4), snapped_txt or sp.text, sp.locator, sp.kind)

        for fname, raw_blob, blob_norm in self._file_blobs:
            if q_norm and q_norm in blob_norm:
                snapped_txt, sim = self._extract_verbatim_window(raw_blob, raw_q)
                return GroundingResult(True, False, True, round(sim, 4), snapped_txt or raw_q, claimed_locator or f"{fname}:fulltext", "prose")

        # 4. Token-filtered fuzzy alignment (>= snap_threshold auto-snap)
        q_toks = _tokenize(raw_q)
        if not q_toks:
            return GroundingResult(False, False, False, 0.0, raw_q, claimed_locator, "none")

        scored_cands: list[tuple[float, IndexedSpan]] = []
        for sp, _, sp_toks in self._norm_spans:
            if not sp_toks:
                continue
            overlap = len(q_toks & sp_toks) / len(q_toks)
            if overlap >= 0.45:
                scored_cands.append((overlap, sp))
        scored_cands.sort(key=lambda pair: pair[0], reverse=True)

        best_sim = 0.0
        best_quote = raw_q
        best_loc = claimed_locator
        best_kind = "none"
        for _, sp in scored_cands[:18]:
            cand_raw, sim = self._extract_verbatim_window(sp.text, raw_q)
            if sim > best_sim:
                best_sim = sim
                best_quote = cand_raw
                best_loc = sp.locator
                best_kind = sp.kind

        if best_sim >= snap_threshold:
            return GroundingResult(True, False, True, round(best_sim, 4), best_quote, best_loc, best_kind)
        return GroundingResult(False, False, False, round(best_sim, 4), raw_q, best_loc or claimed_locator, best_kind)


class _FormatAdapters:
    """Isolated multi-format readers with stdlib fallbacks and silent stderr."""

    @staticmethod
    def read_pdf(path: Path) -> tuple[list[tuple[int, str]], list[tuple[str, list[list[str]]]], list[str]]:
        _quiet_pdf_loggers()
        pages: list[tuple[int, str]] = []
        tables: list[tuple[str, list[list[str]]]] = []
        warnings: list[str] = []

        if fitz is not None:
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    doc = fitz.open(str(path))
                    try:
                        for idx, page in enumerate(doc, start=1):
                            pages.append((idx, page.get_text("text") or ""))
                    finally:
                        doc.close()
                if any(txt.strip() for _, txt in pages):
                    return pages, tables, warnings
            except Exception as exc:
                warnings.append(f"pymupdf_fallback:{path.name}:{type(exc).__name__}")

        if pdfplumber is not None:
            try:
                pages = []
                with contextlib.redirect_stderr(io.StringIO()):
                    with pdfplumber.open(str(path)) as pdf:
                        for idx, page in enumerate(pdf.pages, start=1):
                            pages.append((idx, page.extract_text() or ""))
                            for t_idx, tbl in enumerate(page.extract_tables() or [], start=1):
                                clean_rows = [[(c or "").strip() for c in row] for row in tbl if any(row)]
                                if clean_rows:
                                    tables.append((f"p{idx:02d}_table{t_idx}", clean_rows))
                if any(txt.strip() for _, txt in pages):
                    return pages, tables, warnings
            except Exception as exc:
                warnings.append(f"pdfplumber_fallback:{path.name}:{type(exc).__name__}")

        if pypdf is not None:
            try:
                pages = []
                with contextlib.redirect_stderr(io.StringIO()):
                    reader = pypdf.PdfReader(str(path), strict=False)
                    for idx, page in enumerate(reader.pages, start=1):
                        pages.append((idx, page.extract_text() or ""))
                if any(txt.strip() for _, txt in pages):
                    return pages, tables, warnings
            except Exception as exc:
                warnings.append(f"pypdf_fallback:{path.name}:{type(exc).__name__}")

        # Pure stdlib fallback for uncompressed / FlateDecode PDF streams
        raw = path.read_bytes()
        extracted_chunks: list[str] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
            blob = m.group(1)
            for candidate in (blob,):
                dec = candidate
                try:
                    dec = zlib.decompress(candidate)
                except zlib.error:
                    pass
                text_parts = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", dec)
                if text_parts:
                    joined = " ".join(p.decode("latin-1", errors="ignore") for p in text_parts)
                    if joined.strip():
                        extracted_chunks.append(joined)
        if extracted_chunks:
            pages = [(1, "\n".join(extracted_chunks))]
        else:
            warnings.append(f"pdf_no_extractable_text_layer:{path.name}")
        return pages, tables, warnings

    @staticmethod
    def read_docx(path: Path) -> tuple[list[str], list[tuple[str, list[list[str]]]], list[str]]:
        paragraphs: list[str] = []
        tables: list[tuple[str, list[list[str]]]] = []
        warnings: list[str] = []
        if docx is not None:
            try:
                doc = docx.Document(str(path))
                paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
                for idx, tbl in enumerate(doc.tables, start=1):
                    rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
                    if rows:
                        tables.append((f"docx_table_{idx}", rows))
                return paragraphs, tables, warnings
            except Exception as exc:
                warnings.append(f"python_docx_fallback:{path.name}:{type(exc).__name__}")

        # Stdlib OOXML zip fallback
        try:
            with zipfile.ZipFile(path, "r") as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for p_el in root.findall(".//w:body/w:p", ns):
                txt = "".join(t.text or "" for t in p_el.findall(".//w:t", ns)).strip()
                if txt:
                    paragraphs.append(txt)
            for t_idx, tbl_el in enumerate(root.findall(".//w:body/w:tbl", ns), start=1):
                rows: list[list[str]] = []
                for tr in tbl_el.findall("./w:tr", ns):
                    cells = [
                        "".join(t.text or "" for t in tc.findall(".//w:t", ns)).strip()
                        for tc in tr.findall("./w:tc", ns)
                    ]
                    if any(cells):
                        rows.append(cells)
                if rows:
                    tables.append((f"docx_table_{t_idx}", rows))
        except Exception as exc:
            warnings.append(f"docx_stdlib_parse_error:{path.name}:{type(exc).__name__}")
        return paragraphs, tables, warnings

    @staticmethod
    def read_xlsx(path: Path) -> tuple[list[tuple[str, list[list[str]]]], list[str]]:
        sheets: list[tuple[str, list[list[str]]]] = []
        warnings: list[str] = []
        if openpyxl is not None:
            try:
                wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
                try:
                    for name in wb.sheetnames:
                        ws = wb[name]
                        rows = [
                            ["" if v is None else str(v).strip() for v in r]
                            for r in ws.iter_rows(values_only=True)
                        ]
                        rows = [r for r in rows if any(r)]
                        if rows:
                            sheets.append((name, rows))
                finally:
                    wb.close()
                return sheets, warnings
            except Exception as exc:
                warnings.append(f"openpyxl_fallback:{path.name}:{type(exc).__name__}")

        if pandas is not None:
            try:
                book = pandas.read_excel(str(path), sheet_name=None)
                for name, df in book.items():
                    hdr = [str(c) for c in df.columns]
                    body = [["" if pandas.isna(v) else str(v).strip() for v in row] for row in df.values.tolist()]
                    sheets.append((str(name), [hdr] + body))
                return sheets, warnings
            except Exception as exc:
                warnings.append(f"pandas_xlsx_fallback:{path.name}:{type(exc).__name__}")

        # Pure stdlib zip + XML fallback
        try:
            with zipfile.ZipFile(path, "r") as zf:
                shared: list[str] = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in sroot:
                        shared.append("".join(el.text or "" for el in si.iter() if el.tag.endswith("}t")))
                sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
                for s_idx, sname in enumerate(sheet_names, start=1):
                    root = ET.fromstring(zf.read(sname))
                    rows: list[list[str]] = []
                    for row_el in root.iter():
                        if not row_el.tag.endswith("}row"):
                            continue
                        row_vals: list[str] = []
                        for c_el in row_el:
                            if not c_el.tag.endswith("}c"):
                                continue
                            ctype = c_el.attrib.get("t", "")
                            v_el = next((ch for ch in c_el if ch.tag.endswith("}v")), None)
                            val = v_el.text if v_el is not None and v_el.text is not None else ""
                            if ctype == "s" and val.isdigit() and int(val) < len(shared):
                                val = shared[int(val)]
                            row_vals.append(val.strip())
                        if any(row_vals):
                            rows.append(row_vals)
                    if rows:
                        sheets.append((f"sheet{s_idx}", rows))
        except Exception as exc:
            warnings.append(f"xlsx_stdlib_parse_error:{path.name}:{type(exc).__name__}")
        return sheets, warnings

    @staticmethod
    def read_delimited(path: Path) -> tuple[list[list[str]], list[str]]:
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        text = _read_text_safely(path)
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        rows = [[cell.strip() for cell in row] for row in reader if any(cell.strip() for cell in row)]
        return rows, []

    @staticmethod
    def read_yaml_text(path: Path) -> Any:
        text = _read_text_safely(path)
        if yaml is not None:
            try:
                return yaml.safe_load(text)
            except Exception:
                pass
        out: dict[str, str] = {}
        for ln in text.splitlines():
            if ":" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split(":", 1)
                out[k.strip()] = v.strip().strip("'\"")
        return out


class ManuscriptRepository:
    """Ingests complete case directories without truncation and writes /app/work indices."""

    @staticmethod
    def parse_output_contract(raw_contract: Any) -> tuple[dict[str, Any], list[str], list[str]]:
        normalized: dict[str, Any] = {}
        keys: list[str] = []
        declared_paths: list[str] = []

        if isinstance(raw_contract, dict):
            if "properties" in raw_contract and isinstance(raw_contract["properties"], dict):
                props = raw_contract["properties"]
                normalized = dict(props)
                keys = list(props.keys())
            else:
                normalized = dict(raw_contract)
                keys = list(raw_contract.keys())
        elif isinstance(raw_contract, list):
            for item in raw_contract:
                if isinstance(item, str) and item.strip():
                    k = item.strip()
                    normalized[k] = "any"
                    keys.append(k)
                elif isinstance(item, dict) and item.get("name"):
                    k = str(item["name"]).strip()
                    normalized[k] = item
                    keys.append(k)

        # Scan contract descriptions/values for declared output artifact filenames
        blob = json.dumps(raw_contract, ensure_ascii=False) if raw_contract else ""
        for m in FILENAME_REF_RE.finditer(blob):
            fname = m.group(1)
            if fname.lower() not in {"case.json", "task.md", "result.json"} and fname not in declared_paths:
                declared_paths.append(fname)

        return normalized, keys, declared_paths

    @staticmethod
    def extract_review_facets(case_payload: dict[str, Any], task_text: str) -> list[str]:
        facets: list[str] = []
        for candidate_key in ("review_facets", "facets", "evaluation_facets", "check_facets", "dimensions"):
            val = case_payload.get(candidate_key)
            if isinstance(val, list):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        facets.append(item.strip())
                    elif isinstance(item, dict):
                        lbl = item.get("id") or item.get("name") or item.get("facet")
                        if lbl:
                            facets.append(str(lbl).strip())
        if not facets:
            facets = [
                "study_design",
                "variable_definition",
                "statistical_method",
                "sample_size_power",
                "results_reporting",
            ]
        # Preserve insertion order deduplicated
        seen: set[str] = set()
        ordered: list[str] = []
        for f in facets:
            if f not in seen:
                seen.add(f)
                ordered.append(f)
        return ordered

    def _index_markdown_or_text(
        self,
        rel_name: str,
        raw_text: str,
        spans: list[IndexedSpan],
        tables: list[TableRecord],
        span_counter: list[int],
        table_counter: list[int],
        page: int | None = None,
    ) -> None:
        lines = raw_text.splitlines()
        cur_section = "Header"
        para_buf: list[tuple[int, str]] = []
        md_tbl_buf: list[tuple[int, list[str]]] = []

        def flush_para() -> None:
            if not para_buf:
                return
            start_ln = para_buf[0][0]
            joined = " ".join(txt.strip() for _, txt in para_buf if txt.strip())
            para_buf.clear()
            if not joined:
                return
            span_counter[0] += 1
            sid = f"P{span_counter[0]:03d}"
            pg_part = f":p{page:02d}" if page is not None else ""
            loc = f"{rel_name}{pg_part}#{cur_section}:L{start_ln:03d}"
            spans.append(IndexedSpan(sid, "prose", rel_name, cur_section, page, start_ln, loc, joined))

        def flush_md_table() -> None:
            if len(md_tbl_buf) < 2:
                for ln_no, cells in md_tbl_buf:
                    para_buf.append((ln_no, " | ".join(cells)))
                md_tbl_buf.clear()
                flush_para()
                return
            table_counter[0] += 1
            tid = f"T{table_counter[0]:02d}"
            raw_rows = [(ln_no, cells) for ln_no, cells in md_tbl_buf if not all(re.match(r"^:?-{2,}:?$", c.strip()) for c in cells if c.strip())]
            md_tbl_buf.clear()
            if not raw_rows:
                return
            headers = tuple(raw_rows[0][1])
            body_rows: list[tuple[str, ...]] = []
            row_locs: list[str] = []
            hdr_loc = f"{rel_name}#{cur_section}:{tid}:Header:L{raw_rows[0][0]:03d}"
            spans.append(IndexedSpan(f"{tid}H", "table_header", rel_name, cur_section, page, raw_rows[0][0], hdr_loc, " | ".join(headers)))
            for r_idx, (ln_no, cells) in enumerate(raw_rows[1:], start=1):
                body_rows.append(tuple(cells))
                rloc = f"{rel_name}#{cur_section}:{tid}:R{r_idx:02d}:L{ln_no:03d}"
                row_locs.append(rloc)
                spans.append(IndexedSpan(f"{tid}R{r_idx:02d}", "table_row", rel_name, cur_section, page, ln_no, rloc, " | ".join(cells)))
                for c_idx, cell_val in enumerate(cells):
                    if cell_val.strip():
                        col_lbl = headers[c_idx] if c_idx < len(headers) else f"C{c_idx+1}"
                        cloc = f"{rloc}[{col_lbl}]"
                        spans.append(IndexedSpan(f"{tid}R{r_idx:02d}C{c_idx+1}", "table_cell", rel_name, cur_section, page, ln_no, cloc, cell_val.strip()))
            tables.append(TableRecord(tid, rel_name, cur_section, headers, tuple(body_rows), tuple(row_locs)))

        for ln_no, raw_ln in enumerate(lines, start=1):
            stripped = raw_ln.strip()
            if not stripped:
                flush_md_table()
                flush_para()
                continue
            if stripped.startswith("|") and stripped.count("|") >= 2:
                flush_para()
                cells = [c.strip() for c in stripped.strip("|").split("|")]
                md_tbl_buf.append((ln_no, cells))
                continue
            if md_tbl_buf:
                flush_md_table()
            m_head = HEADING_CUE_RE.match(stripped)
            if m_head and len(stripped) <= 110:
                flush_para()
                clean_h = re.sub(r"^#+\s*", "", stripped).strip().rstrip(":")
                cur_section = clean_h[:60]
                span_counter[0] += 1
                sid = f"P{span_counter[0]:03d}"
                pg_part = f":p{page:02d}" if page is not None else ""
                loc = f"{rel_name}{pg_part}#{cur_section}:L{ln_no:03d}"
                spans.append(IndexedSpan(sid, "prose", rel_name, cur_section, page, ln_no, loc, stripped))
                continue
            para_buf.append((ln_no, stripped))
            # Break long PDF single-spaced paragraphs cleanly at sentence endings when >380 chars
            if page is not None and sum(len(x[1]) for x in para_buf) >= 380 and re.search(r"[.!?。！？]$", stripped):
                flush_para()

        flush_md_table()
        flush_para()

    def _index_grid_table(
        self,
        rel_name: str,
        title: str,
        rows: list[list[str]],
        spans: list[IndexedSpan],
        tables: list[TableRecord],
        table_counter: list[int],
    ) -> None:
        if not rows:
            return
        table_counter[0] += 1
        tid = f"T{table_counter[0]:02d}"
        headers = tuple(rows[0])
        hdr_loc = f"{rel_name}:{tid}:Header:R01"
        spans.append(IndexedSpan(f"{tid}H", "table_header", rel_name, title, None, 1, hdr_loc, " | ".join(headers)))
        body_rows: list[tuple[str, ...]] = []
        row_locs: list[str] = []
        for r_idx, row in enumerate(rows[1:], start=2):
            body_rows.append(tuple(row))
            rloc = f"{rel_name}:{tid}:R{r_idx:02d}"
            row_locs.append(rloc)
            # Index pipe-joined row AND comma-joined variant via row + individual cells
            spans.append(IndexedSpan(f"{tid}R{r_idx:02d}", "table_row", rel_name, title, None, r_idx, rloc, " | ".join(row)))
            for c_idx, cell in enumerate(row):
                if cell.strip():
                    col_lbl = headers[c_idx] if c_idx < len(headers) else f"C{c_idx+1}"
                    spans.append(
                        IndexedSpan(
                            f"{tid}R{r_idx:02d}C{c_idx+1}",
                            "table_cell",
                            rel_name,
                            title,
                            None,
                            r_idx,
                            f"{rloc}[{col_lbl}]",
                            cell.strip(),
                        )
                    )
        tables.append(TableRecord(tid, rel_name, title, headers, tuple(body_rows), tuple(row_locs)))

    def _extract_embedded_json_text(
        self,
        source_label: str,
        payload: Any,
        spans: list[IndexedSpan],
        tables: list[TableRecord],
        span_counter: list[int],
        table_counter: list[int],
        collected_blobs: list[str],
    ) -> None:
        if isinstance(payload, str) and len(payload.strip()) >= 20:
            collected_blobs.append(payload)
            self._index_markdown_or_text(source_label, payload, spans, tables, span_counter, table_counter)
        elif isinstance(payload, list):
            for idx, item in enumerate(payload, start=1):
                if isinstance(item, str) and item.strip():
                    collected_blobs.append(item)
                    span_counter[0] += 1
                    sid = f"P{span_counter[0]:03d}"
                    spans.append(IndexedSpan(sid, "embedded", source_label, "Embedded", None, idx, f"{source_label}:item{idx:02d}", item.strip()))
                elif isinstance(item, dict):
                    sec_name = str(item.get("section") or item.get("heading") or item.get("title") or f"Item{idx}")
                    body = item.get("text") or item.get("content") or item.get("body") or item.get("paragraph")
                    if isinstance(body, str) and body.strip():
                        collected_blobs.append(body)
                        self._index_markdown_or_text(f"{source_label}#{sec_name}", body, spans, tables, span_counter, table_counter)
        elif isinstance(payload, dict):
            for k, v in payload.items():
                if k in {"output_contract", "case_id", "review_facets", "facets", "task_instruction", "task"}:
                    continue
                if isinstance(v, str) and len(v.strip()) >= 40:
                    collected_blobs.append(v)
                    self._index_markdown_or_text(f"{source_label}#{k}", v, spans, tables, span_counter, table_counter)
                elif isinstance(v, (list, dict)) and k.lower() in EMBEDDED_TEXT_KEYS:
                    self._extract_embedded_json_text(f"{source_label}#{k}", v, spans, tables, span_counter, table_counter, collected_blobs)

    def ingest(self, input_dir: Path | None, case_file: Path | None = None) -> IngestedManuscript:
        if case_file is not None:
            if not case_file.is_file():
                return IngestedManuscript(case_id="missing_case", input_state="missing_input", parse_warnings=[f"case_file_missing:{case_file.name}"])
            base_dir = case_file.parent
            resolved_case_file = case_file
        else:
            if input_dir is None or not input_dir.exists() or not input_dir.is_dir():
                return IngestedManuscript(case_id="missing_input", input_state="missing_input", parse_warnings=["input_directory_missing"])
            base_dir = input_dir
            resolved_case_file = base_dir / "case.json"

        case_payload: dict[str, Any] = {}
        parse_warnings: list[str] = []
        if resolved_case_file.is_file():
            try:
                loaded = json.loads(_read_text_safely(resolved_case_file))
                if isinstance(loaded, dict):
                    case_payload = loaded
                else:
                    parse_warnings.append("case_json_not_object")
            except Exception as exc:
                parse_warnings.append(f"case_json_parse_error:{type(exc).__name__}")

        task_path = base_dir / "task.md"
        task_text = _read_text_safely(task_path) if task_path.is_file() else ""
        case_id = str(case_payload.get("case_id") or case_payload.get("id") or "").strip() or "unknown_case"
        contract_norm, contract_keys, declared_paths = self.parse_output_contract(case_payload.get("output_contract"))

        # Also extract declared output file hints from task.md if explicit `/app/output/<file>` appears
        for m in re.finditer(r"/app/output/([A-Za-z0-9][A-Za-z0-9._-]{1,64}\.(?:md|csv|tsv|txt|json))", task_text):
            fn = m.group(1)
            if fn.lower() != "result.json" and fn not in declared_paths:
                declared_paths.append(fn)

        review_facets = self.extract_review_facets(case_payload, task_text)

        spans: list[IndexedSpan] = []
        tables: list[TableRecord] = []
        full_text_by_file: dict[str, str] = {}
        input_files: list[str] = []
        span_counter = [0]
        table_counter = [0]
        had_pdf_without_text = False

        # Scan all files in base_dir recursively (excluding hidden junk)
        candidate_files = sorted(
            p for p in base_dir.rglob("*") if p.is_file() and not p.name.startswith(".") and "__pycache__" not in p.parts
        )
        for fp in candidate_files:
            rel = fp.relative_to(base_dir).as_posix()
            input_files.append(rel)
            if fp.resolve() == resolved_case_file.resolve() or (task_path.is_file() and fp.resolve() == task_path.resolve()):
                continue
            ext = fp.suffix.lower()
            if ext not in SUPPORTED_DATA_EXTS:
                continue

            if ext == ".pdf":
                pages, pdf_tbls, warns = _FormatAdapters.read_pdf(fp)
                parse_warnings.extend(warns)
                non_empty_pages = [(pg, txt) for pg, txt in pages if txt.strip()]
                if not non_empty_pages:
                    had_pdf_without_text = True
                full_text_by_file[rel] = "\n\n".join(txt for _, txt in non_empty_pages)
                for pg, txt in non_empty_pages:
                    self._index_markdown_or_text(rel, txt, spans, tables, span_counter, table_counter, page=pg)
                for t_lbl, t_rows in pdf_tbls:
                    self._index_grid_table(rel, t_lbl, t_rows, spans, tables, table_counter)
            elif ext in {".md", ".txt", ".rst"}:
                txt = _read_text_safely(fp)
                full_text_by_file[rel] = txt
                self._index_markdown_or_text(rel, txt, spans, tables, span_counter, table_counter)
            elif ext == ".docx":
                paras, dtbls, warns = _FormatAdapters.read_docx(fp)
                parse_warnings.extend(warns)
                joined = "\n\n".join(paras)
                full_text_by_file[rel] = joined
                self._index_markdown_or_text(rel, joined, spans, tables, span_counter, table_counter)
                for t_lbl, t_rows in dtbls:
                    self._index_grid_table(rel, t_lbl, t_rows, spans, tables, table_counter)
            elif ext in {".csv", ".tsv"}:
                rows, warns = _FormatAdapters.read_delimited(fp)
                parse_warnings.extend(warns)
                full_text_by_file[rel] = _read_text_safely(fp)
                self._index_grid_table(rel, fp.stem, rows, spans, tables, table_counter)
            elif ext == ".xlsx":
                sheets, warns = _FormatAdapters.read_xlsx(fp)
                parse_warnings.extend(warns)
                sheet_blobs: list[str] = []
                for sname, srows in sheets:
                    self._index_grid_table(rel, sname, srows, spans, tables, table_counter)
                    sheet_blobs.append("\n".join(" | ".join(r) for r in srows))
                full_text_by_file[rel] = "\n\n".join(sheet_blobs)
            elif ext == ".json":
                try:
                    obj = json.loads(_read_text_safely(fp))
                    blobs: list[str] = []
                    self._extract_embedded_json_text(rel, obj, spans, tables, span_counter, table_counter, blobs)
                    full_text_by_file[rel] = "\n\n".join(blobs)
                except Exception as exc:
                    parse_warnings.append(f"json_material_parse_error:{rel}:{type(exc).__name__}")
            elif ext in {".yaml", ".yml"}:
                obj = _FormatAdapters.read_yaml_text(fp)
                blobs = []
                self._extract_embedded_json_text(rel, obj, spans, tables, span_counter, table_counter, blobs)
                full_text_by_file[rel] = "\n\n".join(blobs)

        # Also check case.json itself for embedded manuscript text
        embedded_blobs: list[str] = []
        for key in EMBEDDED_TEXT_KEYS:
            if key in case_payload and case_payload[key]:
                self._extract_embedded_json_text(f"case.json#{key}", case_payload[key], spans, tables, span_counter, table_counter, embedded_blobs)
        if embedded_blobs:
            full_text_by_file["case.json"] = "\n\n".join(embedded_blobs)

        # Determine honest input state
        if not spans and not tables:
            if had_pdf_without_text:
                input_state = "scanned_unreadable"
            else:
                input_state = "empty_input"
        else:
            input_state = "ok"

        return IngestedManuscript(
            case_id=case_id,
            input_state=input_state,
            case_payload=case_payload,
            task_text=task_text,
            output_contract=contract_norm,
            contract_keys=contract_keys,
            review_facets=review_facets,
            declared_output_paths=declared_paths,
            input_files=input_files,
            spans=spans,
            tables=tables,
            parse_warnings=parse_warnings,
            full_text_by_file=full_text_by_file,
        )

    @staticmethod
    def write_work_artifacts(
        manuscript: IngestedManuscript,
        work_dir: Path,
        stat_diagnostics: dict[str, Any] | None = None,
    ) -> tuple[Path, Path]:
        work_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = work_dir / "paper_manifest.json"
        indexed_md_path = work_dir / "indexed_paper.md"

        manifest_data = manuscript.to_manifest_dict(stat_diagnostics=stat_diagnostics)
        manifest_path.write_text(
            json.dumps(manifest_data, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )

        lines: list[str] = [
            f"# Indexed Manuscript & Diagnostics (`{manuscript.case_id}`)",
            "",
            f"- **input_state**: `{manuscript.input_state}`",
            f"- **input_files**: {', '.join(manuscript.input_files) or 'none'}",
            f"- **review_facets**: {', '.join(manuscript.review_facets)}",
            f"- **declared_output_paths**: {', '.join(manuscript.declared_output_paths) or 'none'}",
            f"- **indexed_spans**: {len(manuscript.spans)} | **indexed_tables**: {len(manuscript.tables)}",
        ]
        if manuscript.parse_warnings:
            lines.append(f"- **parse_warnings**: {'; '.join(manuscript.parse_warnings)}")

        lines.extend(["", "## 1. Output Contract", "```json", json.dumps(manuscript.output_contract, ensure_ascii=False, indent=2), "```"])

        if stat_diagnostics:
            lines.extend(["", "## 2. Deterministic RoB 2 / GRADE / SAMPL Diagnostics"])
            summary = stat_diagnostics.get("summary") or {}
            lines.append(
                f"- verified_flaws={summary.get('verified_flaws', 0)} | "
                f"reporting_omissions={summary.get('reporting_omissions', 0)} | "
                f"verified_sound={summary.get('verified_sound', 0)} | "
                f"inferred_design={summary.get('inferred_study_design', 'unknown')} | "
                f"max_detected_n={summary.get('max_study_n')}"
            )
            diags = stat_diagnostics.get("diagnostics") or []
            if diags:
                lines.append("")
                lines.append("| ID | Status | Severity | Category | Locator | Finding |")
                lines.append("|---|---|---|---|---|---|")
                for d in diags:
                    detail = str(d.get("detail", "")).replace("|", "/")
                    loc = str(d.get("locator", "")).replace("|", "/")
                    lines.append(
                        f"| {d.get('check_id')} | {d.get('epistemic_status')} | {d.get('severity')} | "
                        f"{d.get('category')} | `{loc}` | {detail} |"
                    )

            rob2 = stat_diagnostics.get("rob2_profile") or {}
            if rob2:
                lines.extend(["", f"- **RoB 2 Domain Signals**: `{json.dumps(rob2, ensure_ascii=False)}`"])

        lines.extend(["", "## 3. Zero-Truncation Indexed Prose Spans", ""])
        for sp in manuscript.spans:
            if sp.kind in {"prose", "embedded"}:
                lines.append(f"[{sp.span_id}] ({sp.locator}) {sp.text}")

        if manuscript.tables:
            lines.extend(["", "## 4. Zero-Truncation Indexed Tables", ""])
            for tbl in manuscript.tables:
                lines.append(f"### {tbl.table_id}: {tbl.source_file} ({tbl.title})")
                lines.append(f"- Header: `{' | '.join(tbl.headers)}`")
                for rloc, row in zip(tbl.row_locators, tbl.rows):
                    lines.append(f"- [{rloc}] `{' | '.join(row)}`")
                lines.append("")

        indexed_md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return indexed_md_path, manifest_path
