# 异常与对抗失败模式处置手册（Adversarial Failure Playbook）

面对缺页、无文本层扫描件、损毁 JSON 或预算逼近上限等异常场景，系统均须诚实降级、中文说明局限，严禁编造科学事实或崩溃退出。

| Symptom / Edge Condition | Deterministic Recovery Action |
|---|---|
| Missing `/input` directory or missing `case.json` | Write valid `result.json` with `status="insufficient_input"`, `case_id="unknown"`, populate `missing_information` and `uncertainty`; exit `0`. |
| Corrupted / non-JSON `case.json` | Scan remaining files in `/input`, write `result.json` with `status="failed"` and exact parser exception in `errors`; exit `0`. |
| Empty `case.json` (`{}`) with no manuscript files | Write `result.json` with `status="insufficient_input"`, `case_id="unspecified"`, explicit scarcity note; exit `0`. |
| Scanned image-only PDF (`unreadable_scan`) or missing PDF backend | Log file status in `file_notes` and `uncertainty`; mark affected sections/facets `not_checked` with exact cause; never guess unreadable text or numbers; set `status="partial"`. |
| Unparseable figure, chart, or missing statistical output table | Record locator of figure/table in `unverifiable` and `human_confirm`; do not visually invent values or p-values. |
| Partial manuscript (e.g., Abstract only, missing Methods/Results) | Audit strictly the supplied text; mark missing sections/facets `not_checked` with reason; set `status="partial"`. |
| Missing `p`-values, `df`, or sample size `n` | Classify as `not_reported` (`AUTHOR_INPUT_NEEDED`); never infer `df`, back-calculate unobserved raw data, or assume significance. |
| Threshold-only `p < 0.05` without exact `p` or 95% CI | Flag `medium` SAMPL reporting gap requesting exact two-sided `p`-value, test statistic, `df`, effect size, and 95% CI; do not estimate missing CIs. |
| Significant prose claim contradicting reported `p > 0.05` (or vice versa) | Flag `high` (`verified_defect`, inference consistency), quoting both contradictory clauses verbatim. |
| Internal sample size or table-vs-prose contradiction | Log both verbatim quotes in `conflicts` with `resolution="author_reconciliation_required"`; flag `high`; never average or arbitrarily pick one side. |
| Mixed-language manuscript with untranslatable or ambiguous technical passage | Audit clearly interpretable clauses; tag ambiguous passages `unverifiable` in `human_confirm` with exact anchor IDs. |
| Cited reference full text absent | Mark citation-support accuracy `unverifiable` (do not assume citation supports or contradicts claim without source text). |
| Verbatim quote fails `< 0.90` match in `audit` | Replace with exact verbatim substring from `/app/work/indexed_manuscript.txt`, or drop as unverified evidence and move to `human_confirm`. |
| `result.json` exceeds `22,528 B` (22 KB) | Run `bin/review_foundry_cli.py audit --autofix` for lossless progressive compaction; if still over cap, move long narrative blocks to `review-report.md`. |
| Budget approaching Harbor limits (64 calls / 900 s / 16,384 tokens) | Stop further expansion, ensure `result.json` (all contract keys, `<= 22,528 B`) and `review-report.md` are saved cleanly, set `status="partial"`, and document unfinished items in `uncertainty`. |
| Unexpected script exception or read-only `/app/output` | Catch exception safely, write structured `status="failed"` fallback JSON to output (or `/app/work/result.json` if output unwritable), exit `0`. |
