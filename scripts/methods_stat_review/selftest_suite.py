"""Six-scenario adversarial self-test suite for the Research Methods & Statistics Review Suite."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .audit_contract_gate import (
    TARGET_MAX_JSON_BYTES,
    ContractGatekeeper,
    synthesize_oneshot_review,
)
from .fulltext_locator_parser import ManuscriptRepository
from .rob2_grade_sampl_engine import (
    ExactStatMath,
    GradeCertaintyLedger,
    RoB2OutcomeEvaluator,
    SamplStatAuditor,
)


def _scenario_normal_rct_audit(root: Path) -> dict[str, Any]:
    in_dir = root / "s1_in"
    work_dir = root / "s1_work"
    out_dir = root / "s1_out"
    in_dir.mkdir(parents=True, exist_ok=True)

    case_obj = {
        "case_id": "selftest-rct-flaws-01",
        "review_facets": [
            "study_design",
            "variable_definition",
            "statistical_method",
            "sample_size_power",
            "results_reporting",
        ],
        "output_contract": {
            "case_id": "string",
            "status": "string",
            "summary": "string",
            "findings": "array",
            "report_file": "methods_review_report.md",
            "checklist_file": "review_checklist.csv",
        },
    }
    (in_dir / "case.json").write_text(json.dumps(case_obj, indent=2), encoding="utf-8")
    (in_dir / "manuscript.md").write_text(
        "# Randomized Trial of Tele-Titrated Diuretic Therapy\n\n"
        "## Methods\n"
        "We conducted a randomized controlled trial enrolling N = 80 adults (n1 = 39, n2 = 36) across two clinics.\n"
        "Between-group differences were evaluated using Student's t-test.\n\n"
        "## Results\n"
        "Primary remission occurred in 19/75 (31.5%) participants, OR = 0.48 (95% CI [0.55, 0.89]).\n"
        "Secondary systolic pressure fell with t(96) = 1.12, p = 0.008; heart rate difference was p < 0.05 and weight change was NS.\n"
        "Biomarker delta yielded p = 0.041 and quality score p = 0.032.\n",
        encoding="utf-8",
    )
    (in_dir / "endpoints.csv").write_text(
        "Endpoint,Intervention,Control,Estimate,PValue\n"
        "Primary Remission,12/39 (30.8%),7/36 (19.4%),OR 0.48 (95% CI 0.55-0.89),0.008\n"
        "Adverse Events,4/39 (10.3%),3/36 (8.3%),RR 1.23 (95% CI 0.30-5.10),0.77\n",
        encoding="utf-8",
    )

    repo = ManuscriptRepository()
    ms = repo.ingest(in_dir)
    diag_bundle, gate = synthesize_oneshot_review(ms, out_dir, work_dir)
    cats = {d["category"] for d in diag_bundle["diagnostics"]}
    required_cats = {
        "ci_bound_impossibility",
        "test_stat_pvalue_mismatch",
        "df_exceeds_sample_size",
        "proportion_arithmetic_mismatch",
        "sample_size_sum_mismatch",
    }

    # Also verify a quote drawn directly from the CSV table grounds cleanly
    res_obj = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    res_obj["findings"].append(
        {
            "check_id": "TBL-01",
            "facet": "results_reporting",
            "category": "table_cross_check",
            "epistemic_status": "verified_flaw",
            "severity": "critical",
            "locator": "endpoints.csv:T01:R02",
            "quote": "Primary Remission | 12/39 (30.8%) | 7/36 (19.4%) | OR 0.48 (95% CI 0.55-0.89) | 0.008",
            "rationale": "Table endpoint estimate lies outside its 95% CI.",
            "suggested_fix": "Correct OR and 95% CI in endpoints table.",
        }
    )
    (out_dir / "result.json").write_text(json.dumps(res_obj, ensure_ascii=False), encoding="utf-8")
    recheck = ContractGatekeeper.audit(ms, out_dir, autofix=True)

    passed = (
        gate.ok
        and recheck.ok
        and required_cats.issubset(cats)
        and recheck.status == "complete"
        and recheck.quotes_verified == recheck.findings_checked
        and recheck.result_bytes <= TARGET_MAX_JSON_BYTES
        and (out_dir / "methods_review_report.md").is_file()
        and (out_dir / "review_checklist.csv").is_file()
    )
    return {
        "name": "normal_rct_audit",
        "passed": passed,
        "detected_flaws": len(diag_bundle["diagnostics"]),
        "quotes_verified": f"{recheck.quotes_verified}/{recheck.findings_checked}",
        "bytes": recheck.result_bytes,
    }


def _scenario_clean_zero_defect(root: Path) -> dict[str, Any]:
    in_dir = root / "s2_in"
    work_dir = root / "s2_work"
    out_dir = root / "s2_out"
    in_dir.mkdir(parents=True, exist_ok=True)

    (in_dir / "case.json").write_text(
        json.dumps(
            {
                "case_id": "selftest-clean-rct-02",
                "output_contract": {"case_id": "string", "status": "string", "findings": "array", "summary": "string"},
            }
        ),
        encoding="utf-8",
    )
    (in_dir / "clean_paper.md").write_text(
        "# Double-Blind Placebo-Controlled Trial of Structured Aerobic Conditioning\n\n"
        "## Methods\n"
        "Following CONSORT guidelines and pre-registration (NCT06123456), we conducted a double-blind randomized controlled trial "
        "with permuted block allocation concealment via IWRS. Sample size calculation required N = 120 participants (n1 = 60, n2 = 60) "
        "for 90% power at two-sided alpha = 0.05 to detect Cohen's d = 0.60.\n"
        "Normality was verified with the Shapiro-Wilk test and variance homogeneity with Levene's test; primary analysis followed "
        "intention-to-treat with blinded outcome assessor adjudication and multiple imputation sensitivity analysis. "
        "Multiplicity across secondary endpoints was controlled with Benjamini-Hochberg FDR.\n\n"
        "## Results\n"
        "All N = 120 (n1 = 60, n2 = 60) participants completed follow-up. Primary VO2max rose by MD = 3.2 (95% CI [0.8, 5.6]), "
        "t(118) = 2.64, p = 0.0094. Remission occurred in 24/60 (40.0%) vs 12/60 (20.0%), p = 0.017.\n",
        encoding="utf-8",
    )

    repo = ManuscriptRepository()
    ms = repo.ingest(in_dir)
    diag_bundle, gate = synthesize_oneshot_review(ms, out_dir, work_dir)
    res_obj = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    passed = (
        gate.ok
        and gate.status == "complete"
        and diag_bundle["summary"]["verified_flaws"] == 0
        and diag_bundle["summary"]["reporting_omissions"] == 0
        and res_obj["findings"] == []
        and res_obj["recommendation"] == "no_blocking_issues"
    )
    return {
        "name": "clean_zero_defect_manuscript",
        "passed": passed,
        "findings_count": len(res_obj["findings"]),
        "status": gate.status,
    }


def _scenario_rob2_traps() -> dict[str, Any]:
    # 1. Worst-domain floor enforcement
    overall = RoB2OutcomeEvaluator.compute_overall(
        {
            "randomization": "low",
            "deviations": "low",
            "missing_outcome": "high",
            "measurement": "low",
            "selection_reporting": "low",
        }
    )
    # 2. Catch violated floor + forbidden sum-scoring + not_reported conflation
    bad_assessment = {
        "outcome": "all_cause_mortality",
        "total_score": 4,
        "overall": "low",
        "domains": {
            "randomization": {"risk": "low", "procedure_state": "reported"},
            "deviations": {"risk": "some_concerns", "procedure_state": "not_done", "rationale": "Blinding was not reported."},
            "missing_outcome": {"risk": "high", "procedure_state": "not_done"},
            "measurement": {"risk": "low", "procedure_state": "reported"},
            "selection_reporting": {"risk": "low", "procedure_state": "reported"},
        },
    }
    errs = RoB2OutcomeEvaluator.validate_assessment(bad_assessment)
    err_blob = " | ".join(errs)
    passed = (
        overall == "high"
        and "ROB2_WORST_DOMAIN_VIOLATION" in err_blob
        and "ROB2_SUM_SCORING_FORBIDDEN" in err_blob
        and "ROB2_NOT_REPORTED_AS_NOT_DONE" in err_blob
    )
    return {"name": "rob2_worst_domain_and_sum_trap", "passed": passed, "caught_errors": len(errs)}


def _scenario_grade_traps() -> dict[str, Any]:
    # 1. RCT downgraded -1 RoB and -2 inconsistency (I2=82%) -> must be very_low; claiming moderate fails
    rct_bad = GradeCertaintyLedger.evaluate(
        study_design="rct",
        downgrades={"risk_of_bias": -1, "inconsistency": -2},
        upgrades={"large_effect": 1},
        i2_pct=82.0,
        claimed_certainty="moderate",
    )
    # 2. Observational cohort upgraded +1 large_effect +1 dose_response -> high (valid!)
    obs_ok = GradeCertaintyLedger.evaluate(
        study_design="observational_cohort",
        downgrades={},
        upgrades={"large_effect": 1, "dose_response": 1},
        claimed_certainty="high",
    )
    # 3. Verify pure-Python exact p-value math accuracy against known reference values
    p_t = ExactStatMath.two_sided_t_pvalue(1.05, 92)
    p_f = ExactStatMath.f_pvalue(4.0, 2, 30)
    p_c = ExactStatMath.chi2_pvalue(3.8415, 1)
    math_ok = abs(p_t - 0.29647) < 0.001 and abs(p_f - 0.0288) < 0.002 and abs(p_c - 0.05) < 0.002

    v_blob = " | ".join(rct_bad.violations)
    passed = (
        rct_bad.computed_certainty == "very_low"
        and "GRADE_CERTAINTY_MISMATCH" in v_blob
        and "GRADE_UPGRADE_ON_RCT_FORBIDDEN" in v_blob
        and obs_ok.computed_certainty == "high"
        and len(obs_ok.violations) == 0
        and math_ok
    )
    return {"name": "grade_certainty_mismatch_trap", "passed": passed, "math_ok": math_ok}


def _scenario_missing_and_empty(root: Path) -> dict[str, Any]:
    repo = ManuscriptRepository()

    # Missing dir
    miss_ms = repo.ingest(root / "does_not_exist")
    _, miss_gate = synthesize_oneshot_review(miss_ms, root / "s5_miss_out", root / "s5_miss_work")

    # Empty {} case
    empty_in = root / "s5_empty_in"
    empty_in.mkdir(parents=True, exist_ok=True)
    (empty_in / "case.json").write_text("{}\n", encoding="utf-8")
    empty_ms = repo.ingest(empty_in)
    _, empty_gate = synthesize_oneshot_review(empty_ms, root / "s5_empty_out", root / "s5_empty_work")

    passed = (
        miss_gate.ok
        and miss_gate.status == "missing_input"
        and empty_gate.ok
        and empty_gate.status == "empty_input"
    )
    return {
        "name": "missing_and_empty_inputs",
        "passed": passed,
        "missing_status": miss_gate.status,
        "empty_status": empty_gate.status,
    }


def _scenario_stress_compaction(root: Path) -> dict[str, Any]:
    in_dir = root / "s6_in"
    out_dir = root / "s6_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    contract_keys = ["case_id", "status", "summary", "findings", "rob2_assessment", "facet_coverage"]
    (in_dir / "case.json").write_text(
        json.dumps(
            {
                "case_id": "selftest-stress-48kb-06",
                "output_contract": {k: "any" for k in contract_keys},
            }
        ),
        encoding="utf-8",
    )
    quote_line = "Primary endpoint hazard ratio was HR = 0.74 (95% CI [0.80, 0.96]), p = 0.012 across 240 patients."
    (in_dir / "paper.md").write_text(f"# Cardiorenal Outcome Study\n\n## Results\n{quote_line}\n", encoding="utf-8")

    # Construct an intentionally huge >48KB verbose Agent-authored result.json
    verbose_findings = []
    for idx in range(1, 25):
        verbose_findings.append(
            {
                "check_id": f"STR-{idx:02d}",
                "facet": "results_reporting",
                "category": "ci_bound_impossibility",
                "epistemic_status": "verified_flaw",
                "severity": "high",
                "locator": f"paper.md#Results:L004",
                "quote": quote_line,
                "rationale": (
                    f"Detailed verification item {idx}: "
                    + "The point estimate falls strictly outside its reported 95% confidence interval which violates basic statistical coherence. " * 9
                ),
                "suggested_fix": (
                    "Re-export the Cox proportional hazards estimate and Wald/profile-likelihood 95% confidence limits from the validated analysis script. " * 6
                ),
                "background_commentary": "Supplementary methodological commentary explaining Cox regression variance estimation and CI symmetry. " * 8,
            }
        )

    huge_payload = {
        "case_id": "selftest-stress-48kb-06",
        "status": "partial",  # Also test false-partial upgrade on solvable input!
        "summary": "Comprehensive methods audit summary. " * 30,
        "findings": verbose_findings,
        "rob2_assessment": {
            "outcome": "primary_composite",
            "overall": "some_concerns",
            "domains": {
                "randomization": {"risk": "low", "procedure_state": "reported"},
                "deviations": {"risk": "some_concerns", "procedure_state": "not_reported"},
                "missing_outcome": {"risk": "low", "procedure_state": "reported"},
                "measurement": {"risk": "low", "procedure_state": "reported"},
                "selection_reporting": {"risk": "low", "procedure_state": "reported"},
            },
        },
        "facet_coverage": {"study_design": "checked", "results_reporting": "issues_identified"},
        "sources": ["paper.md", "case.json"],
        "uncertainties": ["Raw patient-level survival dataset not included."],
        "change_records": [{"action": "initial_draft"}],
        "embedded_report_markdown": "# Full Draft Report\n\n" + ("Extended section narrative paragraph. " * 120),
    }
    raw_text = json.dumps(huge_payload, ensure_ascii=False, indent=2)
    before_bytes = len(raw_text.encode("utf-8"))
    (out_dir / "result.json").write_text(raw_text, encoding="utf-8")

    ms = ManuscriptRepository().ingest(in_dir)
    gate = ContractGatekeeper.audit(ms, out_dir, autofix=True, max_bytes=TARGET_MAX_JSON_BYTES)
    compacted = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))

    keys_intact = all(k in compacted for k in contract_keys + ["sources", "uncertainties", "change_records"])
    quotes_intact = len(compacted["findings"]) == 24 and all(
        f.get("locator") == "paper.md#Results:L004" and "HR = 0.74" in str(f.get("quote", ""))
        for f in compacted["findings"]
    )
    passed = (
        before_bytes >= 45000
        and gate.ok
        and gate.result_bytes <= TARGET_MAX_JSON_BYTES
        and gate.status == "complete"
        and keys_intact
        and quotes_intact
    )
    return {
        "name": "stress_45kb_lossless_compaction",
        "passed": passed,
        "before_bytes": before_bytes,
        "after_bytes": gate.result_bytes,
        "status_upgraded": gate.status,
    }


def run_all_selftests() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="msr_selftest_") as td:
        root = Path(td)
        results = [
            _scenario_normal_rct_audit(root),
            _scenario_clean_zero_defect(root),
            _scenario_rob2_traps(),
            _scenario_grade_traps(),
            _scenario_missing_and_empty(root),
            _scenario_stress_compaction(root),
        ]
    passed_cnt = sum(1 for r in results if r["passed"])
    return {
        "ok": passed_cnt == len(results),
        "passed": passed_cnt,
        "total": len(results),
        "scenarios": results,
    }
