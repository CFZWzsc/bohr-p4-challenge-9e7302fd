# 证据溯源、原文短引核验与数值守恒准则（Evidence Provenance & Numeric Conservation）

审查正文与缺陷解析使用中文表达；**逐字引文（`verbatim_quote`）必须严格保留源材料的原始语种与字符**，严禁将英文原句改写成中文冒充逐字引文。

## 1. Three Inviolable Provenance Laws

1. **Zero Fabrication**: Never invent numbers, sample sizes, p-values, confidence intervals, DOIs, table entries, software versions, or cited literature claims absent from `/input`. Missing items receive `not_reported` or `AUTHOR_INPUT_NEEDED`.
2. **Exact Re-Traceable Locators**: Every finding MUST include both a structured locator (`file:page/paragraph` or `Anchor ID` from `/app/work/indexed_manuscript.txt`, e.g., `trial_manuscript.md:p007 [A007]`) and a verbatim quote (`<= 140` characters). An assertion without a locator is **not** a valid finding.
3. **Read-Only Input Discipline**: Never alter or delete files under `/input`. Write intermediate indexing artifacts only to `/app/work` and final deliverables only to `/app/output`.

## 2. Verbatim Quote Roles

Tag every evidence object with one of four explicit `quote_role` classifications:

- `direct_evidence`: The quoted contiguous substring directly demonstrates the confirmed methodological defect, statistical impossibility, or verified sound practice.
- `section_anchor`: Used when reporting a `not_reported` omission — quotes the nearest relevant sentence in Methods/Results to anchor *where* the missing disclosure belongs (explicitly noted as an anchor, not proof of wrongdoing).
- `absence_search`: Used when no relevant section exists; records the exact search scope and terms checked (e.g., `"ABSENT: searched Methods & Governance for 'allocation concealment', 'sealed envelope', 'central randomization' — 0 matches"`).
- `citation_tag`: Points to an in-text citation marker (e.g., `[14]`) alongside its immediate claiming clause.

## 3. Automated Quote Verification & Numeric Conservation

Before finishing, `bin/review_foundry_cli.py audit --autofix` checks every quote field (`verbatim_quote`, `quote`, `source_quote`, `evidence_quote`) against the normalized indexed corpus:
- Exact contiguous substring matches pass immediately (`100%` verified).
- Minor punctuation/whitespace drift (`similarity >= 0.90`) is automatically snapped to the exact source substring when `--autofix` is enabled.
- Ungrounded or paraphrased quotes (`similarity < 0.90`) trigger a hard verification failure and MUST be corrected or downgraded to `unverifiable` + `human_confirm`.
- **Numeric conservation**: Every data value cited in a finding or summary must either appear verbatim in the source corpus OR be explicitly labeled as a deterministic recomputation (e.g., `"recomputed 19/104 = 18.27% vs reported 24.0%"`). Never silently round `p < 0.05` into an invented exact `p = 0.03`.

## 4. Handling Internal Conflicts & Unverifiable Claims

- **Internal manuscript conflicts** (e.g., Abstract `N = 112` vs Table 1 sum `104`, or prose mean vs table mean): Record **both** sides in `conflicts` with distinct locators and verbatim quotes (`side_a`, `side_b`, `resolution: "author_reconciliation_required"`). Never average or guess which figure is intended.
- **Unverifiable items**: Place claims that cannot be resolved from the supplied files into `unverifiable` and `human_confirm`, never marking them `pass` or `fail`:
  - Cited references whose full texts are not provided in `/input`.
  - Raw participant-level data checks, original analysis scripts, external plagiarism/retraction databases, or image copyright checks.
  - Raster-only scanned PDFs without OCR text layers, unreadable figures, or corrupted binary attachments.
  - Ambiguous mixed-language passages where exact technical terminology cannot be disambiguated reliably.

## 5. Tone, Precision & Safety Guardrails

- Write as a rigorous biostatistician and methodology editor: concise, evidence-anchored, constructive, zero generic praise or vague advice ("strengthen the analysis").
- Every `suggested_fix` must specify the exact statistical remedy, disclosure to add, or claim attenuation required (e.g., "Re-export the logistic model output so the point estimate and 95% CI correspond to the same regression coefficient, or clarify whether OR=2.45 is adjusted while the CI is unadjusted").
- Never allege fraud, fabrication, or academic misconduct without direct proof; never suggest inserting synthetic or fabricated raw data during revision.
