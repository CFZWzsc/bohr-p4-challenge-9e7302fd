"""SAMPL statistical recomputation & RoB 2 weakest-link checker.

Provides pure-Python exact two-sided p-value distributions (Lentz continued
fractions for regularized incomplete beta/gamma + erfc) with optional scipy
cross-verification wrapped in try/except ImportError, deterministic arithmetic
audits, SAMPL assumption matrix detection, and RoB 2 weakest-link evaluation
that strictly separates `not_reported` from `not_done`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable

from .manuscript_digester import DigestedCorpus, LineAnchor

def _optional_scipy_stats() -> Any:
    """Lazy Gate-C import: pure-stdlib exact continued fractions run by default."""
    try:
        from scipy import stats as scipy_stats  # type: ignore[import-not-found]
        return scipy_stats
    except ImportError:
        return None


class StatCheckVerdict(str, Enum):
    CONSISTENT = "consistent"
    CONFIRMED_IMPOSSIBILITY = "confirmed_impossibility"
    MAJOR_DISCREPANCY = "major_discrepancy"
    REPORTING_GAP = "reporting_gap"
    INDETERMINATE = "indeterminate"


class Rob2DomainRisk(str, Enum):
    LOW = "low"
    SOME_CONCERNS = "some_concerns"
    HIGH = "high"
    NO_INFORMATION = "not_reported"


@dataclass(frozen=True, slots=True)
class StatCheckFinding:
    check_id: str
    category: str
    anchor_id: str
    source_locus: str
    quote: str
    reported_expr: str
    recomputed_expr: str
    verdict: StatCheckVerdict
    severity: str
    rationale: str


@dataclass(frozen=True, slots=True)
class SamplSignal:
    item_key: str
    label: str
    status: str  # reported_present | not_reported | concern_flagged
    evidence_anchor: str
    detail: str


@dataclass(frozen=True, slots=True)
class Rob2DomainOutcome:
    domain_id: str
    domain_name: str
    risk: Rob2DomainRisk
    reporting_status: str  # reported | not_reported | contradiction_flagged
    anchor_id: str
    rationale: str


@dataclass(frozen=True, slots=True)
class Rob2Assessment:
    domains: tuple[Rob2DomainOutcome, ...]
    overall_risk: Rob2DomainRisk
    weakest_link_basis: str
    not_reported_domains: tuple[str, ...]


class ExactDistributions:
    """Pure-stdlib high-accuracy tail probabilities with optional scipy cross-check."""

    @staticmethod
    def _betacf(a: float, b: float, x: float) -> float:
        eps = 3.0e-12
        fpmin = 1.0e-300
        qab = a + b
        qap = a + 1.0
        qam = a - 1.0
        c = 1.0
        d = 1.0 - qab * x / qap
        d = fpmin if abs(d) < fpmin else d
        d = 1.0 / d
        h = d
        for m in range(1, 200):
            m2 = 2 * m
            aa = m * (b - m) * x / ((qam + m2) * (a + m2))
            d = 1.0 + aa * d
            d = fpmin if abs(d) < fpmin else d
            c = 1.0 + aa / c
            c = fpmin if abs(c) < fpmin else c
            d = 1.0 / d
            h *= d * c
            aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
            d = 1.0 + aa * d
            d = fpmin if abs(d) < fpmin else d
            c = 1.0 + aa / c
            c = fpmin if abs(c) < fpmin else c
            d = 1.0 / d
            delta = d * c
            h *= delta
            if abs(delta - 1.0) < eps:
                break
        return h

    @classmethod
    def regularized_beta(cls, a: float, b: float, x: float) -> float:
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        front = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
        if x < (a + 1.0) / (a + b + 2.0):
            return min(1.0, max(0.0, front * cls._betacf(a, b, x) / a))
        return min(1.0, max(0.0, 1.0 - front * cls._betacf(b, a, 1.0 - x) / b))

    @staticmethod
    def regularized_gamma_q(a: float, x: float) -> float:
        if x <= 0.0:
            return 1.0
        if x < a + 1.0:
            ap = a
            term = 1.0 / a
            total = term
            for _ in range(250):
                ap += 1.0
                term *= x / ap
                total += term
                if abs(term) < abs(total) * 1.0e-12:
                    break
            p_lower = total * math.exp(-x + a * math.log(x) - math.lgamma(a))
            return min(1.0, max(0.0, 1.0 - p_lower))
        fpmin = 1.0e-300
        b = x + 1.0 - a
        c = 1.0 / fpmin
        d = 1.0 / (fpmin if abs(b) < fpmin else b)
        h = d
        for i in range(1, 250):
            an = -i * (i - a)
            b += 2.0
            d = an * d + b
            d = fpmin if abs(d) < fpmin else d
            c = b + an / c
            c = fpmin if abs(c) < fpmin else c
            d = 1.0 / d
            delta = d * c
            h *= delta
            if abs(delta - 1.0) < 1.0e-12:
                break
        return min(1.0, max(0.0, math.exp(-x + a * math.log(x) - math.lgamma(a)) * h))

    @classmethod
    def two_sided_t_p(cls, t_val: float, df: float) -> float:
        if df <= 0:
            return float("nan")
        x = df / (df + t_val * t_val)
        return cls.regularized_beta(0.5 * df, 0.5, x)

    @classmethod
    def upper_f_p(cls, f_val: float, df1: float, df2: float) -> float:
        if df1 <= 0 or df2 <= 0 or f_val < 0:
            return float("nan")
        x = df2 / (df2 + df1 * f_val)
        return cls.regularized_beta(0.5 * df2, 0.5 * df1, x)

    @classmethod
    def upper_chi2_p(cls, chi2_val: float, df: float) -> float:
        if df <= 0 or chi2_val < 0:
            return float("nan")
        return cls.regularized_gamma_q(0.5 * df, 0.5 * chi2_val)

    @staticmethod
    def cross_check_scipy(t_val: float, df: float) -> float | None:
        mod = _optional_scipy_stats()
        return None if mod is None else float(2.0 * mod.t.sf(abs(t_val), df))

    @staticmethod
    def two_sided_z_p(z_val: float) -> float:
        return math.erfc(abs(z_val) / math.sqrt(2.0))


# Compiled pattern registry for deterministic statistical scanning
RE_PROP_A = re.compile(r"\b(\d{1,5})\s*/\s*(\d{1,5})\s*\(\s*(\d{1,3}(?:\.\d+)?)\s*%\s*\)")
RE_PROP_B = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%\s*\(\s*(\d{1,5})\s*/\s*(\d{1,5})\s*\)")
RE_CI_EST = re.compile(
    r"\b(OR|aOR|RR|aRR|HR|aHR|MD|SMD|beta|β|diff(?:erence)?)\s*(?:=|:)?\s*"
    r"([-+]?\d+(?:\.\d+)?)\s*\(\s*95%\s*CI\s*[:,]?\s*\[?\s*([-+]?\d+(?:\.\d+)?)\s*(?:to|,|–|-|~)\s*([-+]?\d+(?:\.\d+)?)\s*\]?"
    r"(?:\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+))?\s*\)",
    re.I,
)
RE_T_STAT = re.compile(
    r"\bt\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*([-+]?\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)",
    re.I,
)
RE_F_STAT = re.compile(
    r"\bF\s*\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*(\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)",
    re.I,
)
RE_CHI2_STAT = re.compile(
    r"(?:χ²|chi2|chi-square|X2)\s*\(\s*(?:df\s*=\s*)?(\d+(?:\.\d+)?)\s*\)\s*=\s*(\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)",
    re.I,
)
RE_Z_STAT = re.compile(
    r"\b[zZ]\s*=\s*([-+]?\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)"
)
RE_TOTAL_N = re.compile(
    r"(?:\bN\s*=\s*(\d{2,6})\b|\b(?:[Tt]otal\s+sample|[Ee]nrolled|[Rr]andomized|[Rr]ecruited)\s+(?:of\s+)?(?:N\s*=\s*)?(\d{2,6})\b)"
)
RE_ARM_N = re.compile(r"\bn\s*[_]?\s*[1-6a-zA-Z]?\s*=\s*(\d{1,5})\b")
RE_THRESHOLD_ONLY_P = re.compile(r"\b[pP]\s*<\s*0\.05\b")
RE_NEGATION_CUE = re.compile(
    r"\b(?:without|not\s+(?:described|reported|performed|conducted|provided|adjusted|stated|specified|included|mentioned)|"
    r"no\s+(?:formal|a\s+priori|multiplicity|adjustment|correction|power|sample\s+size|data\s+availability)|"
    r"unadjusted|omitted|absent)\b|(?:未报告|未说明|未进行|未校正|未提供|无先验)",
    re.I,
)


def _clip_quote(text: str, start: int, end: int, radius: int = 45) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    frag = text[lo:hi].strip()
    return frag[:138]


def _p_discrepancy_level(op: str, rep_p: float, calc_p: float) -> tuple[StatCheckVerdict, str]:
    if math.isnan(calc_p):
        return StatCheckVerdict.INDETERMINATE, "low"
    match op:
        case "<" | "≤":
            if calc_p > rep_p * 1.25 and (calc_p - rep_p) > 0.005:
                is_flip = (rep_p <= 0.05 and calc_p > 0.05) or calc_p > rep_p * 3.0
                return (
                    (StatCheckVerdict.CONFIRMED_IMPOSSIBILITY, "high")
                    if is_flip
                    else (StatCheckVerdict.MAJOR_DISCREPANCY, "medium")
                )
            return StatCheckVerdict.CONSISTENT, "info"
        case ">" | "≥":
            if calc_p < rep_p * 0.80 and (rep_p - calc_p) > 0.005:
                is_flip = rep_p >= 0.05 and calc_p < 0.05
                return (
                    (StatCheckVerdict.CONFIRMED_IMPOSSIBILITY, "high")
                    if is_flip
                    else (StatCheckVerdict.MAJOR_DISCREPANCY, "medium")
                )
            return StatCheckVerdict.CONSISTENT, "info"
        case _:
            diff = abs(calc_p - rep_p)
            crosses_05 = (rep_p < 0.05 <= calc_p) or (calc_p < 0.05 <= rep_p)
            if crosses_05 and diff > 0.01:
                return StatCheckVerdict.CONFIRMED_IMPOSSIBILITY, "high"
            if diff > max(0.015, 0.25 * max(rep_p, calc_p)):
                return StatCheckVerdict.MAJOR_DISCREPANCY, "medium"
            return StatCheckVerdict.CONSISTENT, "info"


class SamplRobChecker:
    """Runs deterministic statistical verification, SAMPL assumption matrix, and RoB 2 checks."""

    def evaluate_corpus(self, corpus: DigestedCorpus) -> dict[str, object]:
        stat_findings = self._run_arithmetic_checks(corpus.anchors)
        sampl_matrix = self._scan_sampl_assumptions(corpus.anchors)
        rob2 = self._assess_rob2_weakest_link(corpus.anchors, stat_findings)
        equator_flags = self._scan_equator_governance(corpus.anchors)
        return {
            "stat_findings": stat_findings,
            "sampl_matrix": sampl_matrix,
            "rob2": rob2,
            "equator_flags": equator_flags,
            "impossibility_count": sum(
                1 for f in stat_findings if f.verdict is StatCheckVerdict.CONFIRMED_IMPOSSIBILITY
            ),
            "distribution_engine": "pure_stdlib_lentz_cf",
        }

    def _run_arithmetic_checks(self, anchors: tuple[LineAnchor, ...]) -> tuple[StatCheckFinding, ...]:
        findings: list[StatCheckFinding] = []
        idx = 0

        def _next_id() -> str:
            nonlocal idx
            idx += 1
            return f"STAT-{idx:02d}"

        # Estimate upper bound on study N across anchors (case-sensitive capital N or explicit total cue)
        all_totals: list[tuple[int, LineAnchor]] = []
        for anc in anchors:
            for m in RE_TOTAL_N.finditer(anc.text):
                raw_n = m.group(1) or m.group(2)
                if not raw_n:
                    continue
                n_val = int(raw_n)
                if 4 <= n_val <= 1_000_000:
                    all_totals.append((n_val, anc))
        max_study_n = max((v for v, _ in all_totals), default=0)

        # 1. Cross-anchor arm sum conservation check
        for anc in anchors:
            tot_m = RE_TOTAL_N.search(anc.text)
            arms = [int(m.group(1)) for m in RE_ARM_N.finditer(anc.text)]
            if tot_m and len(arms) >= 2:
                total_rep = int(tot_m.group(1) or tot_m.group(2))
                arm_sum = sum(arms)
                if arm_sum != total_rep:
                    diff = total_rep - arm_sum
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="sample_conservation",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=anc.text[:138],
                            reported_expr=f"N={total_rep} with arms {arms}",
                            recomputed_expr=f"sum(arms)={arm_sum} (delta={diff:+d})",
                            verdict=StatCheckVerdict.CONFIRMED_IMPOSSIBILITY,
                            severity="high",
                            rationale="Subgroup/arm sizes do not sum to stated total N without reconciliation.",
                        )
                    )
                else:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="sample_conservation",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=anc.text[:138],
                            reported_expr=f"N={total_rep} with arms {arms}",
                            recomputed_expr=f"sum(arms)={arm_sum} (exact match)",
                            verdict=StatCheckVerdict.CONSISTENT,
                            severity="info",
                            rationale="Arm sizes sum exactly to total N.",
                        )
                    )

        # 2. Cross-section N discrepancy (e.g., Abstract vs Methods/Table)
        sec_totals: dict[str, tuple[int, LineAnchor]] = {}
        for val, anc in all_totals:
            if anc.section_tag in {"abstract", "methods", "results", "table"} and anc.section_tag not in sec_totals:
                sec_totals[anc.section_tag] = (val, anc)
        if "abstract" in sec_totals and "methods" in sec_totals:
            n_abs, a_abs = sec_totals["abstract"]
            n_met, a_met = sec_totals["methods"]
            if n_abs != n_met:
                findings.append(
                    StatCheckFinding(
                        check_id=_next_id(),
                        category="cross_section_n_conflict",
                        anchor_id=f"{a_abs.anchor_id}/{a_met.anchor_id}",
                        source_locus=f"{a_abs.source_file}:{a_abs.locus} vs {a_met.locus}",
                        quote=a_abs.text[:138],
                        reported_expr=f"Abstract N={n_abs} vs Methods N={n_met}",
                        recomputed_expr=f"delta={n_abs - n_met:+d} (unreconciled across sections)",
                        verdict=StatCheckVerdict.CONFIRMED_IMPOSSIBILITY,
                        severity="high",
                        rationale="Reported sample size differs between Abstract and Methods without explicit flow accounting.",
                    )
                )

        # 3. Per-anchor proportions, CI brackets, test stats & df bounds
        for anc in anchors:
            txt = anc.text

            # 3a. Proportions k/N (pct%) and pct% (k/N)
            prop_hits: list[tuple[int, int, float, int, int]] = []
            for m in RE_PROP_A.finditer(txt):
                prop_hits.append((int(m.group(1)), int(m.group(2)), float(m.group(3)), m.start(), m.end()))
            for m in RE_PROP_B.finditer(txt):
                prop_hits.append((int(m.group(2)), int(m.group(3)), float(m.group(1)), m.start(), m.end()))

            for k, n, rep_pct, s0, s1 in prop_hits:
                if n <= 0 or k > n:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="proportion_arithmetic",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=_clip_quote(txt, s0, s1),
                            reported_expr=f"{k}/{n} ({rep_pct}%)",
                            recomputed_expr="Invalid numerator > denominator or N<=0",
                            verdict=StatCheckVerdict.CONFIRMED_IMPOSSIBILITY,
                            severity="high",
                            rationale="Proportion numerator exceeds denominator or denominator is non-positive.",
                        )
                    )
                    continue
                calc_pct = 100.0 * k / n
                err_pp = abs(calc_pct - rep_pct)
                if err_pp > 0.35:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="proportion_arithmetic",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=_clip_quote(txt, s0, s1),
                            reported_expr=f"{k}/{n} ({rep_pct:.1f}%)",
                            recomputed_expr=f"{calc_pct:.2f}% (delta={rep_pct - calc_pct:+.2f} pp)",
                            verdict=StatCheckVerdict.CONFIRMED_IMPOSSIBILITY if err_pp >= 1.0 else StatCheckVerdict.MAJOR_DISCREPANCY,
                            severity="high" if err_pp >= 1.0 else "medium",
                            rationale="Reported percentage does not match k/N beyond rounding tolerance.",
                        )
                    )
                else:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="proportion_arithmetic",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=_clip_quote(txt, s0, s1),
                            reported_expr=f"{k}/{n} ({rep_pct:.1f}%)",
                            recomputed_expr=f"{calc_pct:.2f}% (within rounding)",
                            verdict=StatCheckVerdict.CONSISTENT,
                            severity="info",
                            rationale="Percentage agrees with k/N.",
                        )
                    )

            # 3b. Effect size & 95% CI containment + null-crossing polarity
            for m in RE_CI_EST.finditer(txt):
                metric, est_s, lo_s, hi_s, p_op, p_s = m.groups()
                est, lo, hi = float(est_s), float(lo_s), float(hi_s)
                is_ratio = metric.upper() in {"OR", "AOR", "RR", "ARR", "HR", "AHR"}
                null_val = 1.0 if is_ratio else 0.0
                issues: list[str] = []
                if lo > hi:
                    issues.append(f"inverted CI bounds ({lo} > {hi})")
                if not (lo <= est <= hi):
                    issues.append(f"point estimate {est} lies outside 95% CI [{lo}, {hi}]")
                if p_op and p_s:
                    pv = float(p_s)
                    ci_excludes_null = (lo > null_val) or (hi < null_val)
                    if (p_op in {"=", "<", "≤"} and pv < 0.045) and not ci_excludes_null:
                        issues.append(f"reported p{p_op}{p_s} claims significance while 95% CI crosses null ({null_val})")
                    if (p_op in {"=", ">", "≥"} and pv > 0.055) and ci_excludes_null:
                        issues.append(f"reported p{p_op}{p_s} is non-significant while 95% CI excludes null ({null_val})")
                if issues:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="ci_envelope_integrity",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=_clip_quote(txt, m.start(), m.end()),
                            reported_expr=f"{metric}={est} (95% CI [{lo}, {hi}])",
                            recomputed_expr="; ".join(issues),
                            verdict=StatCheckVerdict.CONFIRMED_IMPOSSIBILITY,
                            severity="high",
                            rationale="Confidence interval fails basic mathematical containment or null-value polarity.",
                        )
                    )
                else:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="ci_envelope_integrity",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=_clip_quote(txt, m.start(), m.end()),
                            reported_expr=f"{metric}={est} (95% CI [{lo}, {hi}])",
                            recomputed_expr=f"lo <= est <= hi verified (null={null_val})",
                            verdict=StatCheckVerdict.CONSISTENT,
                            severity="info",
                            rationale="Point estimate is contained within ordered 95% CI.",
                        )
                    )

            # 3c. Student t(df) = val, p ...
            for m in RE_T_STAT.finditer(txt):
                df, tval, op, p_str = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
                rep_p = float(p_str)
                calc_p = ExactDistributions.two_sided_t_p(tval, df)
                verdict, sev = _p_discrepancy_level(op, rep_p, calc_p)
                findings.append(
                    StatCheckFinding(
                        check_id=_next_id(),
                        category="t_test_recomputation",
                        anchor_id=anc.anchor_id,
                        source_locus=f"{anc.source_file}:{anc.locus}",
                        quote=_clip_quote(txt, m.start(), m.end()),
                        reported_expr=f"t({df:g})={tval:g}, p{op}{p_str}",
                        recomputed_expr=f"two-sided p={calc_p:.4g}",
                        verdict=verdict,
                        severity=sev,
                        rationale=(
                            "Exact two-sided Student-t p-value contradicts reported p-value."
                            if verdict is not StatCheckVerdict.CONSISTENT
                            else "Exact two-sided Student-t p-value matches reported figure."
                        ),
                    )
                )
                if max_study_n > 0 and df >= max_study_n:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="df_bound_violation",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=_clip_quote(txt, m.start(), m.end()),
                            reported_expr=f"t(df={df:g}) with study N={max_study_n}",
                            recomputed_expr=f"df={df:g} >= max_study_N={max_study_n} (requires df <= N-1 or N-2)",
                            verdict=StatCheckVerdict.CONFIRMED_IMPOSSIBILITY,
                            severity="high",
                            rationale="Degrees of freedom equal or exceed total study sample size (impossible for participant-level t-test).",
                        )
                    )

            # 3d. Snedecor F(df1, df2) = val, p ...
            for m in RE_F_STAT.finditer(txt):
                df1, df2, fval, op, p_str = float(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4), m.group(5)
                rep_p = float(p_str)
                calc_p = ExactDistributions.upper_f_p(fval, df1, df2)
                verdict, sev = _p_discrepancy_level(op, rep_p, calc_p)
                findings.append(
                    StatCheckFinding(
                        check_id=_next_id(),
                        category="f_test_recomputation",
                        anchor_id=anc.anchor_id,
                        source_locus=f"{anc.source_file}:{anc.locus}",
                        quote=_clip_quote(txt, m.start(), m.end()),
                        reported_expr=f"F({df1:g},{df2:g})={fval:g}, p{op}{p_str}",
                        recomputed_expr=f"upper-tail p={calc_p:.4g}",
                        verdict=verdict,
                        severity=sev,
                        rationale=(
                            "Exact F-distribution p-value disagrees with reported p-value."
                            if verdict is not StatCheckVerdict.CONSISTENT
                            else "Exact F-distribution p-value matches reported figure."
                        ),
                    )
                )
                if max_study_n > 0 and (df1 + df2) >= max_study_n:
                    findings.append(
                        StatCheckFinding(
                            check_id=_next_id(),
                            category="df_bound_violation",
                            anchor_id=anc.anchor_id,
                            source_locus=f"{anc.source_file}:{anc.locus}",
                            quote=_clip_quote(txt, m.start(), m.end()),
                            reported_expr=f"F({df1:g},{df2:g}) with study N={max_study_n}",
                            recomputed_expr=f"df1+df2={df1+df2:g} >= N={max_study_n}",
                            verdict=StatCheckVerdict.CONFIRMED_IMPOSSIBILITY,
                            severity="high",
                            rationale="Sum of ANOVA numerator and denominator df equals or exceeds participant count N.",
                        )
                    )

            # 3e. Chi-square chi2(df) = val, p ...
            for m in RE_CHI2_STAT.finditer(txt):
                df, cval, op, p_str = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
                calc_p = ExactDistributions.upper_chi2_p(cval, df)
                verdict, sev = _p_discrepancy_level(op, float(p_str), calc_p)
                findings.append(
                    StatCheckFinding(
                        check_id=_next_id(),
                        category="chi2_recomputation",
                        anchor_id=anc.anchor_id,
                        source_locus=f"{anc.source_file}:{anc.locus}",
                        quote=_clip_quote(txt, m.start(), m.end()),
                        reported_expr=f"chi2({df:g})={cval:g}, p{op}{p_str}",
                        recomputed_expr=f"upper-tail p={calc_p:.4g}",
                        verdict=verdict,
                        severity=sev,
                        rationale="Exact chi-square upper-tail verification.",
                    )
                )

            # 3f. Z-test z = val, p ...
            for m in RE_Z_STAT.finditer(txt):
                zval, op, p_str = float(m.group(1)), m.group(2), m.group(3)
                calc_p = ExactDistributions.two_sided_z_p(zval)
                verdict, sev = _p_discrepancy_level(op, float(p_str), calc_p)
                findings.append(
                    StatCheckFinding(
                        check_id=_next_id(),
                        category="z_test_recomputation",
                        anchor_id=anc.anchor_id,
                        source_locus=f"{anc.source_file}:{anc.locus}",
                        quote=_clip_quote(txt, m.start(), m.end()),
                        reported_expr=f"z={zval:g}, p{op}{p_str}",
                        recomputed_expr=f"two-sided p={calc_p:.4g}",
                        verdict=verdict,
                        severity=sev,
                        rationale="Exact two-sided standard normal verification.",
                    )
                )

        return tuple(findings)

    def _scan_sampl_assumptions(self, anchors: tuple[LineAnchor, ...]) -> tuple[SamplSignal, ...]:
        specs: tuple[tuple[str, str, re.Pattern[str]], ...] = (
            ("normality_check", "Normality assessment (Shapiro-Wilk/KS/Q-Q)", re.compile(r"\b(?:shapiro|kolmogorov|q-q|normality|normally\s+distributed|skew(?:ed|ness)|正态性)\b", re.I)),
            ("homoscedasticity", "Homoscedasticity / variance check (Levene/Bartlett/Welch)", re.compile(r"\b(?:levene|bartlett|homoscedastic|equal\s+variances?|welch|方差齐性)\b", re.I)),
            ("independence_repeated", "Independence / repeated-measures / mixed modeling", re.compile(r"\b(?:repeated\s+measures|mixed-effects?|lmm|gee|clustered|paired|icc|重复测量|混合效应)\b", re.I)),
            ("multiplicity_adjust", "Multiplicity adjustment (Bonferroni/Holm/FDR/Tukey)", re.compile(r"\b(?:bonferroni|holm|benjamini|hochberg|fdr|tukey|dunnett|multiplicity|multiple\s+comparisons?|多重比较)\b", re.I)),
            ("effect_size_ci", "Effect size paired with 95% CI", re.compile(r"\b(?:95%\s*ci|confidence\s+interval|cohen|hedges|odds\s+ratio|hazard\s+ratio|置信区间|效应量)\b", re.I)),
            ("sample_size_power", "A priori sample size & power calculation", re.compile(r"\b(?:power\s+calculation|sample\s+size\s+(?:calculation|estimation)|80%\s*power|90%\s*power|g\*power|样本量估算|把握度|检验效能)\b", re.I)),
            ("missing_data_plan", "Missing data handling (ITT/MI/MMRM/sensitivity)", re.compile(r"\b(?:intention-to-treat|intent-to-treat|\bitt\b|multiple\s+imputation|mmrm|missing\s+at\s+random|complete-case|缺失值|意向性分析)\b", re.I)),
        )
        out: list[SamplSignal] = []
        for key, label, pat in specs:
            positive_hit: LineAnchor | None = None
            negated_hit: LineAnchor | None = None
            for anc in anchors:
                m = pat.search(anc.text)
                if m is None:
                    continue
                # Inspect the local sentence around the match for explicit negation cues
                sent_lo = max(0, anc.text.rfind(".", 0, m.start()) + 1)
                sent_hi = anc.text.find(".", m.end())
                clause = anc.text[sent_lo : (sent_hi if sent_hi != -1 else len(anc.text))]
                if RE_NEGATION_CUE.search(clause):
                    negated_hit = negated_hit or anc
                else:
                    positive_hit = anc
                    break
            if positive_hit is not None:
                out.append(SamplSignal(key, label, "reported_present", positive_hit.anchor_id, f"Matched at {positive_hit.source_file}:{positive_hit.locus}"))
            elif negated_hit is not None:
                status = "concern_flagged" if key == "multiplicity_adjust" else "not_reported"
                out.append(
                    SamplSignal(
                        key,
                        label,
                        status,
                        negated_hit.anchor_id,
                        f"Explicitly noted as omitted/unadjusted at {negated_hit.source_file}:{negated_hit.locus}",
                    )
                )
            else:
                out.append(SamplSignal(key, label, "not_reported", "ABSENT", "Not reported in supplied text (distinct from not_done)"))

        # Threshold-only p<0.05 without exact p values check
        thresh_hits = [a.anchor_id for a in anchors if RE_THRESHOLD_ONLY_P.search(a.text)]
        if thresh_hits:
            out.append(
                SamplSignal(
                    "exact_p_reporting",
                    "Exact p-values vs threshold-only p<0.05",
                    "concern_flagged",
                    ",".join(thresh_hits[:4]),
                    f"Threshold-only p<0.05 detected at {len(thresh_hits)} anchor(s); SAMPL requires exact p-values.",
                )
            )
        else:
            out.append(
                SamplSignal(
                    "exact_p_reporting",
                    "Exact p-values vs threshold-only p<0.05",
                    "reported_present",
                    "CORPUS",
                    "No bare threshold-only p<0.05 truncation detected.",
                )
            )
        return tuple(out)

    def _assess_rob2_weakest_link(
        self, anchors: tuple[LineAnchor, ...], stat_findings: Iterable[StatCheckFinding]
    ) -> Rob2Assessment:
        stats_list = list(stat_findings)

        def _find(pat: str) -> LineAnchor | None:
            rx = re.compile(pat, re.I)
            return next((a for a in anchors if rx.search(a.text)), None)

        # D1: Randomization process (sequence + allocation concealment)
        seq_hit = _find(r"\b(?:randomiz|random\s+number|permuted\s+block|computer-generated|随机分组)\b")
        conceal_hit = _find(r"\b(?:allocation\s+conceal|sealed\s+opaque|central\s+web|interactive\s+web|分配隐藏)\b")
        if seq_hit and conceal_hit:
            d1 = Rob2DomainOutcome("D1", "Randomization process", Rob2DomainRisk.LOW, "reported", seq_hit.anchor_id, "Sequence generation and allocation concealment both reported.")
        elif seq_hit and not conceal_hit:
            d1 = Rob2DomainOutcome("D1", "Randomization process", Rob2DomainRisk.NO_INFORMATION, "not_reported", seq_hit.anchor_id, "Randomization mentioned, but allocation concealment mechanism is not_reported (distinct from not_done).")
        else:
            d1 = Rob2DomainOutcome("D1", "Randomization process", Rob2DomainRisk.NO_INFORMATION, "not_reported", "ABSENT", "Randomization and allocation concealment not_reported in text.")

        # D2: Deviations from intended interventions (blinding + ITT)
        itt_hit = _find(r"\b(?:intention-to-treat|intent-to-treat|\bitt\b|modified\s+itt)\b")
        pp_only = _find(r"\b(?:per-protocol\s+only|completers?\s+only|excluded\s+non-?adherent)\b")
        if pp_only and not itt_hit:
            d2 = Rob2DomainOutcome("D2", "Deviations from intended interventions", Rob2DomainRisk.HIGH, "contradiction_flagged", pp_only.anchor_id, "Analysis restricted to per-protocol/completers without ITT sensitivity check.")
        elif itt_hit:
            d2 = Rob2DomainOutcome("D2", "Deviations from intended interventions", Rob2DomainRisk.LOW, "reported", itt_hit.anchor_id, "ITT analysis reported.")
        else:
            d2 = Rob2DomainOutcome("D2", "Deviations from intended interventions", Rob2DomainRisk.NO_INFORMATION, "not_reported", "ABSENT", "Adherence/ITT handling is not_reported (do not equate with not_done).")

        # D3: Missing outcome data (arm conservation / attrition)
        conservation_fail = next((f for f in stats_list if f.category in {"sample_conservation", "cross_section_n_conflict"} and f.verdict is StatCheckVerdict.CONFIRMED_IMPOSSIBILITY), None)
        missing_hit = _find(r"\b(?:lost\s+to\s+follow-?up|attrition|dropout|withdrew|multiple\s+imputation|mmrm|失访|脱落)\b")
        if conservation_fail is not None:
            d3 = Rob2DomainOutcome("D3", "Missing outcome data", Rob2DomainRisk.HIGH, "contradiction_flagged", conservation_fail.anchor_id, f"Unreconciled participant flow ({conservation_fail.reported_expr}; {conservation_fail.recomputed_expr}).")
        elif missing_hit:
            d3 = Rob2DomainOutcome("D3", "Missing outcome data", Rob2DomainRisk.LOW, "reported", missing_hit.anchor_id, "Attrition/missing outcome handling explicitly reported.")
        else:
            d3 = Rob2DomainOutcome("D3", "Missing outcome data", Rob2DomainRisk.NO_INFORMATION, "not_reported", "ABSENT", "Attrition and missing outcome handling not_reported.")

        # D4: Measurement of the outcome (assessor blinding / objective assay)
        blind_hit = _find(r"\b(?:blinded\s+(?:assessor|evaluator|core-?lab|outcome)|double-?blind|masked\s+outcome|评估者盲法|双盲)\b")
        open_subj = _find(r"\b(?:open-?label|unblinded)\b")
        if blind_hit:
            d4 = Rob2DomainOutcome("D4", "Measurement of the outcome", Rob2DomainRisk.LOW, "reported", blind_hit.anchor_id, "Outcome assessor blinding or masked core-lab measurement reported.")
        elif open_subj:
            d4 = Rob2DomainOutcome("D4", "Measurement of the outcome", Rob2DomainRisk.SOME_CONCERNS, "reported", open_subj.anchor_id, "Open-label/unblinded conduct reported without masked outcome adjudication.")
        else:
            d4 = Rob2DomainOutcome("D4", "Measurement of the outcome", Rob2DomainRisk.NO_INFORMATION, "not_reported", "ABSENT", "Outcome assessor blinding not_reported.")

        # D5: Selection of the reported result (registration + prespecified primary + arithmetic integrity)
        reg_hit = _find(r"\b(?:NCT\d{6,}|ISRCTN\d+|ChiCTR\d+|PROSPERO|pre-?registered|trial\s+registration|临床试验注册)\b")
        stat_imposs = next((f for f in stats_list if f.category in {"ci_envelope_integrity", "t_test_recomputation", "f_test_recomputation", "df_bound_violation"} and f.verdict is StatCheckVerdict.CONFIRMED_IMPOSSIBILITY), None)
        if stat_imposs is not None:
            d5 = Rob2DomainOutcome("D5", "Selection & integrity of reported result", Rob2DomainRisk.HIGH, "contradiction_flagged", stat_imposs.anchor_id, f"Confirmed statistical reporting contradiction ({stat_imposs.check_id}: {stat_imposs.recomputed_expr}).")
        elif reg_hit:
            d5 = Rob2DomainOutcome("D5", "Selection & integrity of reported result", Rob2DomainRisk.LOW, "reported", reg_hit.anchor_id, "Prospective registration identifier reported without arithmetic contradictions.")
        else:
            d5 = Rob2DomainOutcome("D5", "Selection & integrity of reported result", Rob2DomainRisk.NO_INFORMATION, "not_reported", "ABSENT", "Protocol registration / prespecified SAP not_reported.")

        domains = (d1, d2, d3, d4, d5)
        highs = [d.domain_id for d in domains if d.risk is Rob2DomainRisk.HIGH]
        concerns = [d.domain_id for d in domains if d.risk is Rob2DomainRisk.SOME_CONCERNS]
        not_reps = tuple(d.domain_id for d in domains if d.risk is Rob2DomainRisk.NO_INFORMATION)

        # Weakest-link aggregation per Cochrane RoB 2 guidance (not_reported never triggers HIGH alone)
        if highs:
            overall = Rob2DomainRisk.HIGH
            basis = f"Weakest-link rule triggered HIGH due to confirmed concern(s) in {', '.join(highs)}."
        elif concerns or len(not_reps) >= 2:
            overall = Rob2DomainRisk.SOME_CONCERNS
            basis = f"No confirmed HIGH domain; SOME_CONCERNS via {', '.join(concerns or not_reps)} (not_reported kept separate from not_done)."
        elif not_reps:
            overall = Rob2DomainRisk.NO_INFORMATION
            basis = f"Insufficient reporting information in {', '.join(not_reps)}."
        else:
            overall = Rob2DomainRisk.LOW
            basis = "All five RoB 2 domains satisfied low-risk criteria."

        return Rob2Assessment(domains=domains, overall_risk=overall, weakest_link_basis=basis, not_reported_domains=not_reps)

    @staticmethod
    def _scan_equator_governance(anchors: tuple[LineAnchor, ...]) -> dict[str, str]:
        checks = {
            "equator_guideline": r"\b(?:CONSORT|STROBE|PRISMA|ARRIVE|STARD|TRIPOD|SAMPL|SPIRIT)\b",
            "ethics_irb": r"\b(?:IRB|ethics\s+committee|institutional\s+review\s+board|Helsinki|informed\s+consent|伦理)\b",
            "trial_registration": r"\b(?:NCT\d{6,}|ISRCTN\d+|ChiCTR\d+|PROSPERO|registration)\b",
            "coi_disclosure": r"\b(?:conflict(?:s)?\s+of\s+interest|competing\s+interest|利益冲突)\b",
            "data_code_sharing": r"\b(?:data\s+availability|code\s+availability|github\.com|zenodo|osf\.io|supplementary\s+code|代码可用)\b",
            "software_version": r"\b(?:R\s+version\s+\d|SPSS|SAS\s+\d|Stata\s+\d|Python\s+3|GraphPad\s+Prism|scipy|statsmodels)\b",
        }
        result: dict[str, str] = {}
        for name, pattern in checks.items():
            rx = re.compile(pattern, re.I)
            pos_hit: LineAnchor | None = None
            for anc in anchors:
                m = rx.search(anc.text)
                if m is None:
                    continue
                sent_lo = max(0, anc.text.rfind(".", 0, m.start()) + 1)
                sent_hi = anc.text.find(".", m.end())
                clause = anc.text[sent_lo : (sent_hi if sent_hi != -1 else len(anc.text))]
                if name != "coi_disclosure" and RE_NEGATION_CUE.search(clause):
                    continue
                pos_hit = anc
                break
            result[name] = f"reported ({pos_hit.anchor_id})" if pos_hit else "not_reported"
        return result
