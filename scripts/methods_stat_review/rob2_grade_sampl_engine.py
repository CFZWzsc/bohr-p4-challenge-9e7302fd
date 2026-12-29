"""Deterministic M7 Methods & Biostatistics Verifier: Cochrane RoB 2, GRADE, and SAMPL 5-Tuple."""
from __future__ import annotations

import math
import re
import warnings
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

from .fulltext_locator_parser import IndexedSpan, IngestedManuscript

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    try:
        import numpy
    except ImportError:
        numpy = None

    try:
        import scipy
        from scipy import stats as scipy_stats
    except ImportError:
        scipy = None
        scipy_stats = None


# ---------------------------------------------------------------------------
# Pure-Python Exact Distribution Math (with optional scipy cross-acceleration)
# ---------------------------------------------------------------------------
class ExactStatMath:
    """Exact two-sided p-values and statistical arithmetic verifiers (zero external deps required)."""

    @staticmethod
    def _betacf(a: float, b: float, x: float) -> float:
        max_iter = 200
        eps = 3.0e-12
        fpmin = 1.0e-30
        qab = a + b
        qap = a + 1.0
        qam = a - 1.0
        c = 1.0
        d = 1.0 - qab * x / qap
        if abs(d) < fpmin:
            d = fpmin
        d = 1.0 / d
        h = d
        for m in range(1, max_iter + 1):
            m2 = 2 * m
            aa = m * (b - m) * x / ((qam + m2) * (a + m2))
            d = 1.0 + aa * d
            if abs(d) < fpmin:
                d = fpmin
            c = 1.0 + aa / c
            if abs(c) < fpmin:
                c = fpmin
            d = 1.0 / d
            h *= d * c
            aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
            d = 1.0 + aa * d
            if abs(d) < fpmin:
                d = fpmin
            c = 1.0 + aa / c
            if abs(c) < fpmin:
                c = fpmin
            d = 1.0 / d
            delta = d * c
            h *= delta
            if abs(delta - 1.0) < eps:
                break
        return h

    @classmethod
    def reg_incomplete_beta(cls, a: float, b: float, x: float) -> float:
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        log_bt = (
            math.lgamma(a + b)
            - math.lgamma(a)
            - math.lgamma(b)
            + a * math.log(x)
            + b * math.log(1.0 - x)
        )
        bt = math.exp(log_bt)
        if x < (a + 1.0) / (a + b + 2.0):
            return bt * cls._betacf(a, b, x) / a
        return 1.0 - bt * cls._betacf(b, a, 1.0 - x) / b

    @staticmethod
    def reg_upper_gamma(a: float, x: float) -> float:
        if x <= 0.0:
            return 1.0
        eps = 3.0e-12
        fpmin = 1.0e-30
        gln = math.lgamma(a)
        if x < a + 1.0:
            ap = a
            term = 1.0 / a
            total = term
            for _ in range(250):
                ap += 1.0
                term *= x / ap
                total += term
                if abs(term) < abs(total) * eps:
                    break
            p_lower = total * math.exp(-x + a * math.log(x) - gln)
            return max(0.0, min(1.0, 1.0 - p_lower))
        b = x + 1.0 - a
        c = 1.0 / fpmin
        d = 1.0 / b
        h = d
        for i in range(1, 250):
            an = -i * (i - a)
            b += 2.0
            d = an * d + b
            if abs(d) < fpmin:
                d = fpmin
            c = b + an / c
            if abs(c) < fpmin:
                c = fpmin
            d = 1.0 / d
            delta = d * c
            h *= delta
            if abs(delta - 1.0) < eps:
                break
        return max(0.0, min(1.0, math.exp(-x + a * math.log(x) - gln) * h))

    @classmethod
    def two_sided_t_pvalue(cls, t_val: float, df: float) -> float:
        if df <= 0:
            return float("nan")
        if scipy_stats is not None:
            try:
                return float(2.0 * scipy_stats.t.sf(abs(t_val), df))
            except Exception:
                pass
        x = df / (df + t_val * t_val)
        return max(0.0, min(1.0, cls.reg_incomplete_beta(0.5 * df, 0.5, x)))

    @classmethod
    def f_pvalue(cls, f_val: float, df1: float, df2: float) -> float:
        if df1 <= 0 or df2 <= 0 or f_val < 0:
            return float("nan")
        if scipy_stats is not None:
            try:
                return float(scipy_stats.f.sf(f_val, df1, df2))
            except Exception:
                pass
        if f_val == 0.0:
            return 1.0
        x = df2 / (df2 + df1 * f_val)
        return max(0.0, min(1.0, cls.reg_incomplete_beta(0.5 * df2, 0.5 * df1, x)))

    @classmethod
    def chi2_pvalue(cls, chi2_val: float, df: float) -> float:
        if df <= 0 or chi2_val < 0:
            return float("nan")
        if scipy_stats is not None:
            try:
                return float(scipy_stats.chi2.sf(chi2_val, df))
            except Exception:
                pass
        return cls.reg_upper_gamma(0.5 * df, 0.5 * chi2_val)

    @staticmethod
    def two_sided_z_pvalue(z_val: float) -> float:
        return max(0.0, min(1.0, math.erfc(abs(z_val) / math.sqrt(2.0))))

    @staticmethod
    def verify_proportion(k: int, n: int, reported_pct: float, tol_pp: float = 0.6) -> dict[str, Any]:
        if n <= 0:
            return {"valid": False, "reason": "zero_denominator", "exact_pct": None, "diff_pp": None}
        if k < 0 or k > n:
            return {"valid": False, "reason": "numerator_exceeds_denominator", "exact_pct": round(100.0 * k / n, 2), "diff_pp": None}
        exact = 100.0 * k / n
        diff = abs(exact - reported_pct)
        return {
            "valid": diff <= tol_pp,
            "reason": "ok" if diff <= tol_pp else "percentage_mismatch",
            "exact_pct": round(exact, 2),
            "diff_pp": round(diff, 2),
        }

    @staticmethod
    def verify_ci_bounds(estimate: float, lower: float, upper: float) -> dict[str, Any]:
        if lower > upper:
            return {"valid": False, "reason": "inverted_ci_bounds", "estimate": estimate, "lower": lower, "upper": upper}
        if estimate < lower - 1e-9 or estimate > upper + 1e-9:
            return {"valid": False, "reason": "estimate_outside_ci", "estimate": estimate, "lower": lower, "upper": upper}
        return {"valid": True, "reason": "ok", "estimate": estimate, "lower": lower, "upper": upper}


# ---------------------------------------------------------------------------
# Cochrane RoB 2 Per-Outcome Evaluator (Worst-Domain Floor, Anti-Sum-Scoring)
# ---------------------------------------------------------------------------
ROB2_DOMAINS: tuple[str, ...] = (
    "randomization",
    "deviations",
    "missing_outcome",
    "measurement",
    "selection_reporting",
)
ROB2_RISK_RANK: dict[str, int] = {"low": 0, "some_concerns": 1, "high": 2}
ROB2_RANK_LABEL: dict[int, str] = {0: "low", 1: "some_concerns", 2: "high"}
ROB2_SUM_KEYS = {"total_score", "sum_score", "rob_score", "score_sum", "domain_sum", "points", "numeric_score"}

ROB2_DOMAIN_CUES: dict[str, dict[str, re.Pattern[str]]] = {
    "randomization": {
        "present": re.compile(r"\b(randomi[sz](?:ed|ation)|permuted\s+block|allocation\s+concealment|sealed\s+envelopes|interactive\s+web\s+response|IWRS|随机分配|分配隐藏)\b", re.I),
        "not_done": re.compile(r"\b(non-randomi[sz]ed|quasi-random|alternat(?:e|ing)\s+allocation|no\s+allocation\s+concealment|unconcealed|非随机|未隐藏分配)\b", re.I),
    },
    "deviations": {
        "present": re.compile(r"\b(double-?blind(?:ed)?|triple-?blind|placebo-?controlled|intention-to-treat|ITT\b|masked\s+participants|双盲|意向性分析)\b", re.I),
        "not_done": re.compile(r"\b(open-?label|unblinded|unmasked|per-protocol\s+only|开放标签|未设盲)\b", re.I),
    },
    "missing_outcome": {
        "present": re.compile(r"\b(lost\s+to\s+follow-?up|attrition|multiple\s+imputation|MMRM|sensitivity\s+analysis|CONSORT\s+flow|complete\s+follow-?up|失访|多重填补|敏感性分析)\b", re.I),
        "not_done": re.compile(r"\b(complete-case\s+only\s+without\s+sensitivity|excluded\s+non-?adherent|未处理缺失)\b", re.I),
    },
    "measurement": {
        "present": re.compile(r"\b(blinded\s+outcome\s+assessor|central\s+adjudication|independent\s+adjudication|central\s+laboratory|objective\s+endpoint|结局评估者设盲|中心实验室)\b", re.I),
        "not_done": re.compile(r"\b(unblinded\s+assessor|unmasked\s+investigator\s+assessment|评估者未设盲)\b", re.I),
    },
    "selection_reporting": {
        "present": re.compile(r"\b(NCT\d{6,}|ISRCTN\d+|ChiCTR[A-Z0-9-]+|ClinicalTrials\.gov|pre-?specified\s+statistical\s+analysis\s+plan|pre-?registered\s+protocol|试验注册|预先声明)\b", re.I),
        "not_done": re.compile(r"\b(post-?hoc\s+primary\s+endpoint|unregistered\s+trial|outcome\s+switched|事后更改主要终点|未注册)\b", re.I),
    },
}


@dataclass(frozen=True)
class RoB2DomainSignal:
    domain: str
    procedure_state: str  # reported | not_done | not_reported
    suggested_risk: str  # low | some_concerns | high
    locator: str
    quote: str


class RoB2OutcomeEvaluator:
    """Cochrane RoB 2 per-outcome 5-domain evaluator enforcing worst-domain floor."""

    @staticmethod
    def _normalize_risk(raw: str) -> str:
        s = re.sub(r"[\s-]+", "_", str(raw or "").strip().lower())
        if s in {"low", "low_risk"}:
            return "low"
        if s in {"some_concerns", "some_concern", "moderate", "unclear"}:
            return "some_concerns"
        if s in {"high", "high_risk"}:
            return "high"
        return s

    @classmethod
    def compute_overall(cls, domain_judgments: dict[str, str], escalate_three_concerns: bool = False) -> str:
        ranks: list[int] = []
        some_count = 0
        for dom in ROB2_DOMAINS:
            norm = cls._normalize_risk(domain_judgments.get(dom, ""))
            if norm not in ROB2_RISK_RANK:
                raise ValueError(f"Invalid or missing RoB 2 risk for domain '{dom}': {domain_judgments.get(dom)!r}")
            r = ROB2_RISK_RANK[norm]
            ranks.append(r)
            if r == 1:
                some_count += 1
        worst = max(ranks)
        if escalate_three_concerns and worst == 1 and some_count >= 3:
            return "high"
        return ROB2_RANK_LABEL[worst]

    @classmethod
    def validate_assessment(cls, assessment: dict[str, Any]) -> list[str]:
        issues: list[str] = []
        if not isinstance(assessment, dict):
            return ["ROB2_INVALID_STRUCTURE: assessment must be a dict"]

        # Reject forbidden arithmetic domain-score summation
        for k, v in assessment.items():
            kl = str(k).lower()
            if kl in ROB2_SUM_KEYS:
                issues.append(f"ROB2_SUM_SCORING_FORBIDDEN: key '{k}' implies arithmetic summation across RoB 2 domains")
            if isinstance(v, str) and re.search(r"\b[0-5]\s*/\s*5\b", v) and "score" in kl:
                issues.append(f"ROB2_SUM_SCORING_FORBIDDEN: numeric score '{v}' in '{k}'")

        domains_obj = assessment.get("domains") if isinstance(assessment.get("domains"), dict) else assessment
        parsed_domains: dict[str, str] = {}
        for dom in ROB2_DOMAINS:
            raw_entry = domains_obj.get(dom)
            if isinstance(raw_entry, dict):
                risk_raw = raw_entry.get("risk") or raw_entry.get("judgment") or raw_entry.get("level") or ""
                proc_state = str(raw_entry.get("procedure_state") or raw_entry.get("info_status") or "").lower()
                evidence_txt = str(raw_entry.get("quote") or raw_entry.get("rationale") or "").lower()
                if proc_state == "not_done" and any(
                    cue in evidence_txt for cue in ("not reported", "no information", "not mentioned", "未报告", "未说明")
                ):
                    issues.append(
                        f"ROB2_NOT_REPORTED_AS_NOT_DONE:{dom}: conflates 'No information'/'not_reported' with 'not_done'"
                    )
            else:
                risk_raw = str(raw_entry or "")
            norm = cls._normalize_risk(risk_raw)
            if norm not in ROB2_RISK_RANK:
                issues.append(f"ROB2_MISSING_OR_INVALID_DOMAIN:{dom}")
            else:
                parsed_domains[dom] = norm

        if len(parsed_domains) == len(ROB2_DOMAINS):
            floor_overall = cls.compute_overall(parsed_domains)
            claimed_raw = assessment.get("overall") or assessment.get("overall_risk") or ""
            claimed = cls._normalize_risk(claimed_raw)
            if claimed not in ROB2_RISK_RANK:
                issues.append(f"ROB2_MISSING_OVERALL: expected at least '{floor_overall}'")
            elif ROB2_RISK_RANK[claimed] < ROB2_RISK_RANK[floor_overall]:
                issues.append(
                    f"ROB2_WORST_DOMAIN_VIOLATION: claimed overall='{claimed}' violates worst-domain floor='{floor_overall}'"
                )
        return issues

    @classmethod
    def scan_manuscript_domains(cls, spans: Sequence[IndexedSpan], is_rct: bool) -> dict[str, Any]:
        signals: dict[str, RoB2DomainSignal] = {}
        prose_spans = [s for s in spans if s.kind in {"prose", "embedded"}]
        for dom in ROB2_DOMAINS:
            cues = ROB2_DOMAIN_CUES[dom]
            not_done_hit = None
            present_hit = None
            for sp in prose_spans:
                if not_done_hit is None and cues["not_done"].search(sp.text):
                    not_done_hit = sp
                if present_hit is None and cues["present"].search(sp.text):
                    present_hit = sp
            if not_done_hit is not None:
                signals[dom] = RoB2DomainSignal(
                    domain=dom,
                    procedure_state="not_done",
                    suggested_risk="high" if dom in {"randomization", "selection_reporting"} else "some_concerns",
                    locator=not_done_hit.locator,
                    quote=not_done_hit.text[:160],
                )
            elif present_hit is not None:
                signals[dom] = RoB2DomainSignal(
                    domain=dom,
                    procedure_state="reported",
                    suggested_risk="low",
                    locator=present_hit.locator,
                    quote=present_hit.text[:160],
                )
            else:
                signals[dom] = RoB2DomainSignal(
                    domain=dom,
                    procedure_state="not_reported",
                    suggested_risk="some_concerns",
                    locator="",
                    quote="",
                )
        judgments = {d: sig.suggested_risk for d, sig in signals.items()}
        return {
            "applicable": is_rct,
            "per_outcome_note": "Evaluate separately per primary/secondary outcome; never sum domain scores.",
            "overall_worst_domain_floor": cls.compute_overall(judgments),
            "domains": {d: asdict(sig) for d, sig in signals.items()},
        }


# ---------------------------------------------------------------------------
# GRADE 5-Down / 3-Up Certainty Engine
# ---------------------------------------------------------------------------
GRADE_LEVELS: tuple[str, ...] = ("very_low", "low", "moderate", "high")
GRADE_RANK: dict[str, int] = {lvl: idx for idx, lvl in enumerate(GRADE_LEVELS)}
GRADE_DOWNGRADE_DOMAINS: tuple[str, ...] = (
    "risk_of_bias",
    "inconsistency",
    "indirectness",
    "imprecision",
    "publication_bias",
)
GRADE_UPGRADE_DOMAINS: tuple[str, ...] = (
    "large_effect",
    "dose_response",
    "opposing_confounding",
)


@dataclass(frozen=True)
class GradeEvaluation:
    study_design: str
    starting_certainty: str
    downgrade_total: int
    upgrade_total: int
    computed_certainty: str
    claimed_certainty: str | None
    violations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GradeCertaintyLedger:
    """Deterministic GRADE 5-downgrade / 3-upgrade certainty verifier."""

    @staticmethod
    def _norm_level(raw: str | None) -> str | None:
        if not raw:
            return None
        s = re.sub(r"[\s-]+", "_", str(raw).strip().lower())
        return s if s in GRADE_RANK else None

    @classmethod
    def evaluate(
        cls,
        study_design: str,
        downgrades: dict[str, int] | None = None,
        upgrades: dict[str, int] | None = None,
        i2_pct: float | None = None,
        ci_crosses_null: bool | None = None,
        claimed_certainty: str | None = None,
    ) -> GradeEvaluation:
        design_norm = str(study_design or "rct").strip().lower()
        is_rct = any(k in design_norm for k in ("rct", "random", "trial"))
        start_idx = 3 if is_rct else 1
        violations: list[str] = []

        dg_map = downgrades or {}
        ug_map = upgrades or {}
        dg_total = 0
        for dom in GRADE_DOWNGRADE_DOMAINS:
            val = int(dg_map.get(dom, 0))
            if val > 0:
                val = -val  # Accept magnitude 1/2 or signed -1/-2 cleanly
            if val < -2:
                violations.append(f"GRADE_INVALID_DOWNGRADE:{dom}={val} (allowed 0, -1, -2)")
                val = -2
            dg_total += val

        if i2_pct is not None and i2_pct >= 75.0 and int(dg_map.get("inconsistency", 0)) == 0:
            violations.append(f"GRADE_INCONSISTENCY_UNACCOUNTED: I2={i2_pct}% >= 75% with 0 inconsistency downgrade")
        if ci_crosses_null is True and int(dg_map.get("imprecision", 0)) == 0:
            violations.append("GRADE_IMPRECISION_REVIEW_REQUIRED: 95% CI crosses null with 0 imprecision downgrade")

        ug_total = 0
        for dom in GRADE_UPGRADE_DOMAINS:
            val = int(ug_map.get(dom, 0))
            if val < 0 or val > 2:
                violations.append(f"GRADE_INVALID_UPGRADE:{dom}={val} (allowed 0..2)")
                val = max(0, min(2, val))
            ug_total += val

        if is_rct and ug_total > 0:
            violations.append(f"GRADE_UPGRADE_ON_RCT_FORBIDDEN: observational upgrade (+{ug_total}) applied to RCT")
            ug_total = 0
        elif not is_rct and ug_total > 0 and dg_total < 0:
            violations.append(f"GRADE_UPGRADE_DESPITE_DOWNGRADES: upgrades (+{ug_total}) applied alongside downgrades ({dg_total})")

        final_idx = max(0, min(3, start_idx + dg_total + ug_total))
        computed = GRADE_LEVELS[final_idx]
        claimed_norm = cls._norm_level(claimed_certainty)
        if claimed_certainty is not None:
            if claimed_norm is None:
                violations.append(f"GRADE_UNKNOWN_CERTAINTY_LABEL:{claimed_certainty}")
            elif claimed_norm != computed:
                violations.append(
                    f"GRADE_CERTAINTY_MISMATCH: claimed='{claimed_norm}' != computed='{computed}' "
                    f"(start={GRADE_LEVELS[start_idx]}, downgrades={dg_total}, upgrades={ug_total})"
                )

        return GradeEvaluation(
            study_design=design_norm,
            starting_certainty=GRADE_LEVELS[start_idx],
            downgrade_total=dg_total,
            upgrade_total=ug_total,
            computed_certainty=computed,
            claimed_certainty=claimed_norm,
            violations=tuple(violations),
        )


# ---------------------------------------------------------------------------
# SAMPL 5-Tuple, Arithmetic & Design Auditor
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class DiagnosticItem:
    check_id: str
    facet: str
    category: str
    epistemic_status: str  # verified_flaw | reporting_omission | verified_sound
    severity: str  # critical | high | medium | low | info
    locator: str
    quote: str
    detail: str
    suggested_fix: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Compiled domain patterns
CI_WITH_EST_RE = re.compile(
    r"(?P<metric>\b(?:OR|HR|RR|IRR|MD|SMD|beta|β|diff(?:erence)?|Cohen'?s\s+d|Hedges'?\s+g|mean\s+difference|hazard\s+ratio|odds\s+ratio|risk\s+ratio)\b)?\s*"
    r"(?:[:=]\s*)?(?P<est>[-+]?\d+(?:\.\d+)?)%?\s*"
    r"(?:,?\s*\(\s*95%\s*CI\s*[:=,]?\s*[\[\(]?\s*(?P<lo>[-+]?\d+(?:\.\d+)?)%?\s*(?:,|to|–|—|(?<=[\d%])\s*-\s*(?=[-+0-9]))\s*(?P<hi>[-+]?\d+(?:\.\d+)?)%?\s*[\]\)]?\s*\)|"
    r",?\s*95%\s*CI\s*[:=]?\s*[\[\(]?\s*(?P<lo2>[-+]?\d+(?:\.\d+)?)%?\s*(?:,|to|–|—)\s*(?P<hi2>[-+]?\d+(?:\.\d+)?)%?\s*[\]\)]?)",
    re.IGNORECASE,
)
T_STAT_RE = re.compile(
    r"\bt\s*\(\s*(?P<df>\d+(?:\.\d+)?)\s*\)\s*=\s*(?P<val>[-+]?\d+(?:\.\d+)?)\s*[,;]\s*p\s*(?P<op>[=<>≤≥])\s*(?P<p>0?\.\d+)",
    re.IGNORECASE,
)
F_STAT_RE = re.compile(
    r"\bF\s*\(\s*(?P<df1>\d+(?:\.\d+)?)\s*,\s*(?P<df2>\d+(?:\.\d+)?)\s*\)\s*=\s*(?P<val>\d+(?:\.\d+)?)\s*[,;]\s*p\s*(?P<op>[=<>≤≥])\s*(?P<p>0?\.\d+)",
    re.IGNORECASE,
)
CHI2_STAT_RE = re.compile(
    r"(?:\bchi2\b|\bchi-square\b|χ²|χ2)\s*\(\s*(?:df\s*=\s*)?(?P<df>\d+(?:\.\d+)?)(?:\s*,\s*N\s*=\s*\d+)?\s*\)\s*=\s*(?P<val>\d+(?:\.\d+)?)\s*[,;]\s*p\s*(?P<op>[=<>≤≥])\s*(?P<p>0?\.\d+)",
    re.IGNORECASE,
)
Z_STAT_RE = re.compile(
    r"\bz\s*=\s*(?P<val>[-+]?\d+(?:\.\d+)?)\s*[,;]\s*p\s*(?P<op>[=<>≤≥])\s*(?P<p>0?\.\d+)",
    re.IGNORECASE,
)
PROP_PCT_RE = re.compile(
    r"\b(?P<k>\d{1,5})\s*(?:/|\bof\b)\s*(?P<n>\d{1,5})\s*\(\s*(?P<pct>\d{1,3}(?:\.\d+)?)\s*%\s*\)",
    re.IGNORECASE,
)
TOTAL_N_RE = re.compile(
    r"(?:\bN\s*=\s*(?P<n1>\d{2,6})\b|\benrolled\s+(?P<n2>\d{2,6})\s+(?:patients|participants|subjects|adults|individuals)\b|"
    r"\btotal\s+of\s+(?P<n3>\d{2,6})\s+(?:patients|participants|subjects|adults|samples)\b|共纳入\s*(?P<n4>\d{2,6})\s*(?:例|名))",
    re.IGNORECASE,
)
ARM_PAIR_RE = re.compile(
    r"\bN\s*=\s*(?P<tot>\d{2,5})\b[^.;\n]{0,120}?\(\s*n(?:1|_1|A)?\s*=\s*(?P<a1>\d{1,5})\s*(?:,|;|and|vs\.?)\s*n(?:2|_2|B)?\s*=\s*(?P<a2>\d{1,5})\s*\)",
    re.IGNORECASE,
)
BARE_P_THRESHOLD_RE = re.compile(r"\bp\s*(?:<|≤|>|≥)\s*(?:0\.05|0\.01|0\.10)\b", re.IGNORECASE)
BARE_NS_RE = re.compile(r"(?:\bNS\b|\(ns\)|p\s*=\s*NS\b)", re.IGNORECASE)
EXACT_P_RE = re.compile(r"\bp\s*=\s*0?\.\d+", re.IGNORECASE)
P_LT_001_RE = re.compile(r"\bp\s*<\s*0\.001\b|\bp\s*<\s*0\.0001\b", re.IGNORECASE)
I2_RE = re.compile(r"(?:\bI2\b|I\^2|I²)\s*=\s*(\d{1,3}(?:\.\d+)?)\s*%", re.IGNORECASE)

PRETEST_CUE_RE = re.compile(
    r"\b(Shapiro-?Wilk|Kolmogorov-?Smirnov|Anderson-?Darling|Levene'?s?|Bartlett'?s?|Q-?Q\s+plot|normality|homoscedasticity|variance\s+homogeneity|正态性检验|方差齐性)\b",
    re.I,
)
PARAMETRIC_CUE_RE = re.compile(r"\b(Student'?s?\s+t-?test|independent\s+t-?test|paired\s+t-?test|Welch'?s?\s+t-?test|ANOVA|ANCOVA|Pearson\s+correlation|linear\s+regression|t检验|方差分析)\b", re.I)
MULTIPLICITY_CUE_RE = re.compile(
    r"\b(Bonferroni|Holm(?:-Bonferroni)?|Benjamini-?Hochberg|FDR|false\s+discovery\s+rate|Tukey|Dunnett|Hochberg|Sidak|multiplicity|hierarchical\s+testing|gatekeeping|多重比较校正)\b",
    re.I,
)
POWER_CUE_RE = re.compile(r"\b(sample\s+size\s+(?:calculation|estimation|justification)|power\s+analysis|\b(?:80|85|90|95)%\s+power|G\*Power|two-?sided\s+(?:alpha|α)|样本量估算|检验效能)\b", re.I)
EFFECT_CI_CUE_RE = re.compile(r"\b(95%\s*CI|confidence\s+interval|Cohen'?s\s+d|Hedges'?\s+g|eta-?squared|ηp²|odds\s+ratio|\bOR\b|hazard\s+ratio|\bHR\b|risk\s+ratio|\bRR\b|mean\s+difference|置信区间|效应量)\b", re.I)
OBSERVATIONAL_CUE_RE = re.compile(r"\b(cross-?sectional|retrospective\s+cohort|prospective\s+cohort|case-?control|observational\s+study|registry\s+study|STROBE|横断面研究|回顾性队列|病例对照|观察性研究)\b", re.I)
RCT_CUE_RE = re.compile(r"\b(randomi[sz]ed\s+(?:controlled\s+)?trial|\bRCT\b|CONSORT|随机对照试验)\b", re.I)
META_CUE_RE = re.compile(r"\b(systematic\s+review|meta-?analysis|PRISMA|系统综述|荟萃分析)\b", re.I)
ANIMAL_CUE_RE = re.compile(r"\b(ARRIVE|mice|rats|murine|animal\s+experiment|动物实验)\b", re.I)
CAUSAL_OVERCLAIM_RE = re.compile(
    r"\b(proves?\s+that|proved\s+that|demonstrates?\s+a\s+causal|causally\s+(?:reduces?|increases?|drives?)|directly\s+causes?|establishes?\s+causality)\b|证明.{0,12}因果|直接导致",
    re.I,
)
ATTRITION_EXPLAIN_RE = re.compile(r"\b(lost\s+to\s+follow-?up|dropped\s+out|withdrew|excluded|discontinued|attrition|missing\s+data|失访|脱落|剔除)\b", re.I)
REPEATED_MEAS_RE = re.compile(r"\b(repeated\s+measures|longitudinal|mixed-?effects?|GEE|multiple\s+time\s*points|observations?\s+per\s+subject|重复测量|混合效应)\b", re.I)
GUIDELINE_CUES = {
    "CONSORT": re.compile(r"\bCONSORT\b", re.I),
    "STROBE": re.compile(r"\bSTROBE\b", re.I),
    "PRISMA": re.compile(r"\bPRISMA\b", re.I),
    "ARRIVE": re.compile(r"\bARRIVE\b", re.I),
}


class SamplStatAuditor:
    """Runs deterministic statistical arithmetic, SAMPL 5-tuple, and study-design audits."""

    @staticmethod
    def _infer_design(full_text: str) -> str:
        if META_CUE_RE.search(full_text):
            return "systematic_review_meta_analysis"
        if RCT_CUE_RE.search(full_text):
            return "randomized_controlled_trial"
        if OBSERVATIONAL_CUE_RE.search(full_text):
            return "observational_study"
        if ANIMAL_CUE_RE.search(full_text):
            return "preclinical_animal_study"
        return "unspecified"

    @staticmethod
    def _p_contradiction(reported_op: str, reported_p: float, exact_p: float) -> tuple[bool, str]:
        if math.isnan(exact_p):
            return False, ""
        op = reported_op.strip()
        if op in {"<", "≤"}:
            if exact_p > reported_p * 1.35 + 0.002:
                return True, f"reported p {op} {reported_p:g} contradicted by exact p = {exact_p:.4g}"
            return False, ""
        if op in {">", "≥"}:
            if exact_p < reported_p * 0.75 - 0.002:
                return True, f"reported p {op} {reported_p:g} contradicted by exact p = {exact_p:.4g}"
            return False, ""
        # Exact '=' comparison: catch polarity flips across 0.05 or large numeric discrepancy
        abs_diff = abs(exact_p - reported_p)
        rel_diff = abs_diff / max(reported_p, 1e-6)
        polarity_flip = (reported_p < 0.05 <= exact_p and abs_diff > 0.01) or (exact_p < 0.05 <= reported_p and abs_diff > 0.01)
        large_err = abs_diff > 0.015 and rel_diff > 0.25
        if polarity_flip or large_err:
            return True, f"reported p = {reported_p:g} contradicts recomputed exact two-sided p = {exact_p:.4g}"
        return False, ""

    def audit_manuscript(self, manuscript: IngestedManuscript) -> dict[str, Any]:
        if manuscript.input_state != "ok":
            return {
                "summary": {
                    "inferred_study_design": "unknown",
                    "max_study_n": None,
                    "verified_flaws": 0,
                    "reporting_omissions": 0,
                    "verified_sound": 0,
                    "i2_values": [],
                },
                "rob2_profile": {},
                "diagnostics": [],
            }

        all_spans = [s for s in manuscript.spans if s.kind in {"prose", "embedded", "table_row"}]
        full_corpus = "\n".join(s.text for s in all_spans)
        design = self._infer_design(full_corpus)
        is_rct = design == "randomized_controlled_trial"
        has_repeated_measures = bool(REPEATED_MEAS_RE.search(full_corpus))

        # Collect plausible study sample sizes (avoid years 1990-2035 unless explicitly 'N = ...')
        sample_ns: list[tuple[int, str, str]] = []
        for sp in all_spans:
            for m in TOTAL_N_RE.finditer(sp.text):
                raw_n = next(g for g in m.groups() if g is not None)
                val = int(raw_n)
                if 4 <= val <= 500000:
                    sample_ns.append((val, sp.locator, m.group(0)))
        max_study_n = max((x[0] for x in sample_ns), default=None)

        diagnostics: list[DiagnosticItem] = []
        seq = [0]

        def add_diag(
            facet: str,
            category: str,
            epistemic_status: str,
            severity: str,
            locator: str,
            quote: str,
            detail: str,
            fix: str,
        ) -> None:
            seq[0] += 1
            diagnostics.append(
                DiagnosticItem(
                    check_id=f"MSR-{seq[0]:02d}",
                    facet=facet,
                    category=category,
                    epistemic_status=epistemic_status,
                    severity=severity,
                    locator=locator,
                    quote=quote.strip()[:180],
                    detail=detail,
                    suggested_fix=fix,
                )
            )

        p_value_occurrences = 0
        bare_p_flagged = False
        i2_values: list[float] = []

        for sp in all_spans:
            txt = sp.text

            # 1. Confidence interval envelope & inversion check
            for m in CI_WITH_EST_RE.finditer(txt):
                est = float(m.group("est"))
                lo = float(m.group("lo") if m.group("lo") is not None else m.group("lo2"))
                hi = float(m.group("hi") if m.group("hi") is not None else m.group("hi2"))
                chk = ExactStatMath.verify_ci_bounds(est, lo, hi)
                if not chk["valid"]:
                    add_diag(
                        facet="results_reporting",
                        category="ci_bound_impossibility",
                        epistemic_status="verified_flaw",
                        severity="critical",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"{chk['reason']}: estimate={est:g} with 95% CI [{lo:g}, {hi:g}] is mathematically impossible.",
                        fix="Recompute point estimate and 95% confidence limits from raw model output and verify lower <= estimate <= upper.",
                    )

            # 2. Student-t exact p-value + df <= N check
            for m in T_STAT_RE.finditer(txt):
                p_value_occurrences += 1
                df_val = float(m.group("df"))
                t_val = float(m.group("val"))
                op = m.group("op")
                rep_p = float(m.group("p"))
                exact_p = ExactStatMath.two_sided_t_pvalue(t_val, df_val)
                bad, msg = self._p_contradiction(op, rep_p, exact_p)
                if bad:
                    add_diag(
                        facet="statistical_method",
                        category="test_stat_pvalue_mismatch",
                        epistemic_status="verified_flaw",
                        severity="critical",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"t({df_val:g}) = {t_val:g}: {msg}.",
                        fix="Re-extract the t-statistic, degrees of freedom, and exact two-sided p-value directly from statistical software logs.",
                    )
                if max_study_n is not None and not has_repeated_measures and df_val >= max_study_n:
                    add_diag(
                        facet="sample_size_power",
                        category="df_exceeds_sample_size",
                        epistemic_status="verified_flaw",
                        severity="critical",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"Reported df={df_val:g} >= declared study sample size N={max_study_n} without repeated-measures structure.",
                        fix="Verify analytical sample size and degrees of freedom (two-sample t-test requires df <= N - 2).",
                    )

            # 3. F-test exact p-value + df check
            for m in F_STAT_RE.finditer(txt):
                p_value_occurrences += 1
                df1 = float(m.group("df1"))
                df2 = float(m.group("df2"))
                f_val = float(m.group("val"))
                op = m.group("op")
                rep_p = float(m.group("p"))
                exact_p = ExactStatMath.f_pvalue(f_val, df1, df2)
                bad, msg = self._p_contradiction(op, rep_p, exact_p)
                if bad:
                    add_diag(
                        facet="statistical_method",
                        category="test_stat_pvalue_mismatch",
                        epistemic_status="verified_flaw",
                        severity="critical",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"F({df1:g}, {df2:g}) = {f_val:g}: {msg}.",
                        fix="Reconcile ANOVA F-statistic, numerator/denominator df, and exact p-value against original output.",
                    )
                if max_study_n is not None and not has_repeated_measures and (df1 + df2) >= max_study_n:
                    add_diag(
                        facet="sample_size_power",
                        category="df_exceeds_sample_size",
                        epistemic_status="verified_flaw",
                        severity="critical",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"Reported F({df1:g}, {df2:g}) implies df1+df2={df1+df2:g} >= max study N={max_study_n}.",
                        fix="Verify total observations and model degrees of freedom (df1 + df2 = N - 1 for one-way ANOVA).",
                    )

            # 4. Chi-square exact p-value check
            for m in CHI2_STAT_RE.finditer(txt):
                p_value_occurrences += 1
                df_val = float(m.group("df"))
                x2_val = float(m.group("val"))
                op = m.group("op")
                rep_p = float(m.group("p"))
                exact_p = ExactStatMath.chi2_pvalue(x2_val, df_val)
                bad, msg = self._p_contradiction(op, rep_p, exact_p)
                if bad:
                    add_diag(
                        facet="statistical_method",
                        category="test_stat_pvalue_mismatch",
                        epistemic_status="verified_flaw",
                        severity="high",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"chi2({df_val:g}) = {x2_val:g}: {msg}.",
                        fix="Recompute contingency table chi-square statistic, df, and exact p-value (note continuity correction if used).",
                    )

            # 5. Z-test exact p-value check
            for m in Z_STAT_RE.finditer(txt):
                p_value_occurrences += 1
                z_val = float(m.group("val"))
                op = m.group("op")
                rep_p = float(m.group("p"))
                exact_p = ExactStatMath.two_sided_z_pvalue(z_val)
                bad, msg = self._p_contradiction(op, rep_p, exact_p)
                if bad:
                    add_diag(
                        facet="statistical_method",
                        category="test_stat_pvalue_mismatch",
                        epistemic_status="verified_flaw",
                        severity="high",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"z = {z_val:g}: {msg}.",
                        fix="Verify z-score and exact two-sided p-value from the underlying regression or rank test.",
                    )

            # 6. Proportion k/N (pct%) arithmetic check
            for m in PROP_PCT_RE.finditer(txt):
                k_val = int(m.group("k"))
                n_val = int(m.group("n"))
                pct_val = float(m.group("pct"))
                chk = ExactStatMath.verify_proportion(k_val, n_val, pct_val)
                if not chk["valid"]:
                    add_diag(
                        facet="results_reporting",
                        category="proportion_arithmetic_mismatch",
                        epistemic_status="verified_flaw",
                        severity="high",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"{k_val}/{n_val} equals {chk['exact_pct']}%, not reported {pct_val:g}% (diff={chk['diff_pp']} pp).",
                        fix="Reconcile numerator, denominator, and percentage across text and tables.",
                    )

            # 7. Arm sum N vs (n1, n2) attrition mismatch
            for m in ARM_PAIR_RE.finditer(txt):
                tot = int(m.group("tot"))
                a1 = int(m.group("a1"))
                a2 = int(m.group("a2"))
                if a1 + a2 != tot and not ATTRITION_EXPLAIN_RE.search(txt):
                    add_diag(
                        facet="sample_size_power",
                        category="sample_size_sum_mismatch",
                        epistemic_status="verified_flaw",
                        severity="high",
                        locator=sp.locator,
                        quote=m.group(0),
                        detail=f"Arm counts n1={a1} + n2={a2} = {a1 + a2} != declared N={tot} (unaccounted delta={tot - (a1 + a2)}).",
                        fix="Provide a CONSORT/STROBE participant flow accounting for every enrolled, excluded, and analyzed participant.",
                    )

            # 8. Bare NS or threshold p<0.05 without exact p (exempting p<0.001)
            if not bare_p_flagged:
                m_thr = BARE_P_THRESHOLD_RE.search(txt)
                m_ns = BARE_NS_RE.search(txt)
                if m_thr and not P_LT_001_RE.search(m_thr.group(0)):
                    # Ignore methodological alpha definition phrases like "two-sided p < 0.05 was considered significant"
                    window = txt[max(0, m_thr.start() - 45) : min(len(txt), m_thr.end() + 55)].lower()
                    if not any(kw in window for kw in ("considered", "defined as", "significance level", "threshold", "two-sided alpha", "显著性水平")):
                        bare_p_flagged = True
                        add_diag(
                            facet="results_reporting",
                            category="sampl_threshold_only_pvalue",
                            epistemic_status="reporting_omission",
                            severity="medium",
                            locator=sp.locator,
                            quote=txt[max(0, m_thr.start() - 25) : min(len(txt), m_thr.end() + 35)],
                            detail=f"Threshold-only '{m_thr.group(0)}' reported instead of exact p-value per SAMPL guidelines.",
                            fix="Replace threshold-only p-values (except p < 0.001) with exact two-sided p-values plus 95% CIs.",
                        )
                elif m_ns and not EXACT_P_RE.search(txt):
                    bare_p_flagged = True
                    add_diag(
                        facet="results_reporting",
                        category="sampl_bare_ns_reporting",
                        epistemic_status="reporting_omission",
                        severity="medium",
                        locator=sp.locator,
                        quote=txt[max(0, m_ns.start() - 25) : min(len(txt), m_ns.end() + 35)],
                        detail="Bare 'NS' reported without exact p-value or 95% confidence interval.",
                        fix="Report exact p-values and effect estimates with 95% CIs rather than bare 'NS'.",
                    )

            # 9. Observational causal overclaiming guard
            if design == "observational_study":
                m_cause = CAUSAL_OVERCLAIM_RE.search(txt)
                if m_cause:
                    add_diag(
                        facet="study_design",
                        category="causal_overclaiming_observational",
                        epistemic_status="verified_flaw",
                        severity="high",
                        locator=sp.locator,
                        quote=txt[max(0, m_cause.start() - 35) : min(len(txt), m_cause.end() + 45)],
                        detail=f"Observational design uses causal claim '{m_cause.group(0)}' unsupported by randomization.",
                        fix="Revise causal wording to associational language and explicitly discuss residual confounding per STROBE.",
                    )

            # 10. Collect I2 heterogeneity metrics for GRADE cross-check
            for m_i2 in I2_RE.finditer(txt):
                i2_values.append(float(m_i2.group(1)))

            p_value_occurrences += len(EXACT_P_RE.findall(txt))

        # Corpus-level SAMPL 5-tuple completeness checks (strictly tagged reporting_omission, never misconduct!)
        first_loc = all_spans[0].locator if all_spans else ""
        first_quote = all_spans[0].text[:120] if all_spans else ""
        if PARAMETRIC_CUE_RE.search(full_corpus) and not PRETEST_CUE_RE.search(full_corpus):
            add_diag(
                facet="statistical_method",
                category="sampl_missing_assumption_pretest",
                epistemic_status="reporting_omission",
                severity="medium",
                locator=first_loc,
                quote=first_quote,
                detail="Parametric test reported without documented normality or variance-homogeneity assessment (not_reported).",
                fix="State how distributional assumptions (e.g., Shapiro-Wilk, Q-Q plot, Levene test) were checked or justify robust/nonparametric alternatives.",
            )
        if p_value_occurrences >= 3 and not MULTIPLICITY_CUE_RE.search(full_corpus):
            add_diag(
                facet="statistical_method",
                category="sampl_missing_multiplicity_control",
                epistemic_status="reporting_omission",
                severity="medium",
                locator=first_loc,
                quote=first_quote,
                detail=f"Multiple inferential tests detected ({p_value_occurrences} p-value cues) without reported multiplicity correction (not_reported).",
                fix="Specify family-wise error or FDR adjustment (e.g., Holm-Bonferroni, Benjamini-Hochberg, hierarchical testing) or label secondary endpoints exploratory.",
            )
        if p_value_occurrences >= 1 and not EFFECT_CI_CUE_RE.search(full_corpus):
            add_diag(
                facet="results_reporting",
                category="sampl_missing_effect_size_ci",
                epistemic_status="reporting_omission",
                severity="medium",
                locator=first_loc,
                quote=first_quote,
                detail="Inferential p-values reported without standardized effect sizes or 95% confidence intervals (not_reported).",
                fix="Pair every primary inferential test with point effect size and 95% confidence interval per SAMPL.",
            )
        if not POWER_CUE_RE.search(full_corpus) and design in {"randomized_controlled_trial", "observational_study", "preclinical_animal_study"}:
            add_diag(
                facet="sample_size_power",
                category="missing_power_justification",
                epistemic_status="reporting_omission",
                severity="medium",
                locator=first_loc,
                quote=first_quote,
                detail="A priori sample size / statistical power calculation not reported in manuscript (not_reported).",
                fix="Report target effect size source, two-sided alpha, desired power, and attrition allowance used to justify N.",
            )

        rob2_profile = RoB2OutcomeEvaluator.scan_manuscript_domains(manuscript.spans, is_rct=is_rct)
        verified_flaws = sum(1 for d in diagnostics if d.epistemic_status == "verified_flaw")
        reporting_omissions = sum(1 for d in diagnostics if d.epistemic_status == "reporting_omission")
        verified_sound = 0 if (verified_flaws or reporting_omissions) else len(manuscript.review_facets)

        expected_guideline = {
            "randomized_controlled_trial": "CONSORT",
            "observational_study": "STROBE",
            "systematic_review_meta_analysis": "PRISMA",
            "preclinical_animal_study": "ARRIVE",
        }.get(design)
        guideline_mentioned = bool(expected_guideline and GUIDELINE_CUES[expected_guideline].search(full_corpus))

        return {
            "summary": {
                "inferred_study_design": design,
                "expected_reporting_guideline": expected_guideline,
                "guideline_mentioned": guideline_mentioned,
                "max_study_n": max_study_n,
                "verified_flaws": verified_flaws,
                "reporting_omissions": reporting_omissions,
                "verified_sound": verified_sound,
                "i2_values": i2_values,
            },
            "rob2_profile": rob2_profile,
            "diagnostics": [d.to_dict() for d in diagnostics],
        }
