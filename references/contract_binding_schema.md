# 动态输出契约绑定、中文产出与 22 KB 预算规范（Dynamic Contract & 22 KB Budget Schema）

## 1. 契约优先与 `"status": "answered"` 映射规则

`/input/case.json -> output_contract` 是 `/app/output/result.json` 的唯一权威结构；分析字段以中文填写、短引保留源语种。当稿件完整可读时，默认写入 `"status": "answered"`（若运行时 `output_contract` 显式声明枚举则严格匹配契约枚举；绝不在完整可读输入上输出 `"complete"` 或 `"partial"` 偏离基准契约）。StatReviewFoundry 自动兼容四种 Harbor 契约形态：
1. Plain key-to-type `dict` (`{"case_id": "string", "findings": "array", ...}`)
2. JSON Schema object (`{"properties": {...}, "required": [...]}`)
3. Wrapped fields container (`{"fields": [...]}` or `{"fields": {...}}`)
4. List of key names or field descriptors (`["summary", ...]` or `[{"name": "summary", "type": "string"}]`)

**Binding Rules:**
- Preserve every declared root key name verbatim — never rename, merge, or drop keys.
- Copy `case_id` verbatim from `/input/case.json`.
- When the manuscript is readable, every required contract root key MUST carry substantive content (zero `null`, `""`, `{}`, `[]`, `"TODO"`, or `"pending"` stubs). Only genuinely empty optional diagnostic lists (`errors`, `conflicts`, `missing_information`, `uncertainties`) may remain empty when none exist.

## 2. Hard 22 KB (`22,528 B`) Budget Guard on `/app/output/result.json`

To prevent token truncation and bloated JSON payloads while preserving full analytical depth:
- Put comprehensive narrative discussion, full prose tables, and detailed author response guidance in `/app/output/review-report.md` (`8–16 KB`).
- Keep `/app/output/result.json` strictly `<= 22,528 B` (target `8–18 KB` when authoring):
  - Keep `verbatim_quote` strings focused and concise (`<= 140` characters).
  - Never paste long multi-paragraph manuscript sections or full markdown reports inside `result.json` fields.
  - Reference companion files (`review-report.md`, `stat_recomputations.csv`, `checklist.csv`, `rob2_sampl_summary.json`) cleanly by relative filename.
- During Stage 5 (`audit --autofix`), if `/app/output/result.json` exceeds `22,528 B`, `ReviewReportAssembler` automatically applies three-tier lossless compaction (compact JSON separators -> secondary prose tightening -> quote length capping) while strictly preserving 100% of root keys, locators, verdicts, severities, and recomputed numbers.

## 3. Deliverable Suite under `/app/output/`

| File | Producer | Purpose |
|---|---|---|
| `result.json` | Agent (Stage 4) + verified/compacted (Stage 5) | Contract-complete structured audit (`<= 22,528 B`) covering all root keys + `case_id` |
| `review-report.md` | Agent (Stage 3) | Author-ready Markdown methodological & statistical review report |
| `stat_recomputations.csv` | `digest` (Stage 1) | Deterministic offline verification ledger for proportions, CIs, `t`/`F`/`chi2`/`z`, `df`, and `N` conservation |
| `checklist.csv` | `audit --autofix` (Stage 5) | Synced one-row-per-finding tabular checklist (`id, facet, verdict_class, severity, location, verbatim_quote, issue, suggested_fix`) |
| `rob2_sampl_summary.json` | `audit --autofix` (Stage 5) | Machine-readable RoB 2 weakest-link + SAMPL matrix + EQUATOR governance snapshot |

## 4. Honest `status` Semantics

Follow explicit `status` enum values if declared in `output_contract`; otherwise apply these exact definitions:
- `complete` (or `answered` when contract prefers): All readable materials audited, every declared facet covered, every confirmed impossibility addressed, quotes verified, and `result.json <= 22,528 B`.
- `partial`: Core manuscript partially readable (missing sections, unreadable scanned figures/tables, unresolved conflicts, or halted near execution budget) with explicit scope limits recorded in `uncertainty`.
- `insufficient_input`: No readable manuscript payload supplied under `/input`.
- `failed`: Corrupted `case.json` or fatal parsing error (still writes parseable `result.json`, exit code `0`).
- `blocked`: Environment/permission barrier preventing completion.

## 5. Recommended `review-report.md` Section Order

1. **Executive Verdict & Scope** (severity tally, RoB 2 weakest-link overall judgment, recommendation derived strictly from reported severities: `major_revision` if any `high`, `minor_revision` if `medium` without `high`, `no_blocking_issues` otherwise — explicitly scoped as methodological guidance, not editorial accept/reject).
2. **Confirmed Methodological & Statistical Flaws (`verified_defect`)** (grouped by `high` then `medium`, each with anchor/locator, verbatim quote, recomputation math, inferential impact, and actionable fix).
3. **Reporting Omissions (`not_reported`, Distinct from `not_done`)** (SAMPL, RoB 2 `NI`, and EQUATOR gaps requiring author clarification).
4. **Verified Sound Practices (`sound_no_defect`)** (explicitly crediting compliant design/statistics).
5. **Five-Facet & Six-Topic Coverage Matrix** (Design, Variables, Statistics, Sample Size/Power, Results Reporting + Factual, Citation, Method, Statistical, Argument Chain, Norms: `issue_found` / `checked_no_issue` / `not_checked` + reason).
6. **Conflicts, Unverifiable Items & Scope Boundaries**.
