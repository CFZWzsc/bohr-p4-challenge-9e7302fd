"""Exact pure-stdlib statistical distribution quadrature and deterministic arithmetic audit.

Computes exact two-sided Student-t, Pearson-r, standard normal z, and upper-tail
Snedecor-F and chi-square p-values using 16-point composite Gauss-Legendre
quadrature over smooth trigonometric/rational transforms (zero external packages
required; optional scipy cross-check lazily wrapped in try...except ImportError).

Audits:
  1. Subgroup arm-sum conservation & cross-section sample size consistency
  2. Proportion k/N vs pct% arithmetic and numerator<=denominator bounds
  3. Effect-size & 95% CI ordering, point-estimate containment, and null polarity
  4. Exact t(df), F(df1,df2), chi2(df), z, r(df) p-value & df<N upper-bound verification
  5. Prose-vs-p-value polarity contradictions (significant claim with p>0.05 or vice versa)
  6. Skewed positive-variable Mean +/- SD red flag (SD >= Mean)
  7. Bare threshold-only p < 0.05 / NS reporting detection
"""

from __future__ import annotations

import math
import re
from typing import Callable

from .types_spec import CaseCorpus, SourceSpan, StatAuditRecord

# 16-node Gauss-Legendre abscissae and weights on [-1, 1] (symmetric pairs)
_GL16_HALF_X: tuple[float, ...] = (
    0.09501250983763744,
    0.28160355077925891,
    0.45801677765722739,
    0.61787624440264375,
    0.75540440835500303,
    0.86563120238783174,
    0.94457502307323258,
    0.98940093499164993,
)
_GL16_HALF_W: tuple[float, ...] = (
    0.18945061045506850,
    0.18260341504492359,
    0.16915651939500254,
    0.14959598881657673,
    0.12462897125553387,
    0.09515851168249278,
    0.06225352393864789,
    0.02715245941175409,
)


def _gl16_interval(fn: Callable[[float], float], lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.0
    mid = 0.5 * (lo + hi)
    half = 0.5 * (hi - lo)
    acc = 0.0
    for xk, wk in zip(_GL16_HALF_X, _GL16_HALF_W):
        dx = half * xk
        acc += wk * (fn(mid - dx) + fn(mid + dx))
    return half * acc


def _composite_gl(fn: Callable[[float], float], breaks: list[float]) -> float:
    total = 0.0
    for i in range(len(breaks) - 1):
        total += _gl16_interval(fn, breaks[i], breaks[i + 1])
    return total


def _log_beta(a: float, b: float) -> float:
    return math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)


def pval_z(z_val: float) -> float:
    """Exact two-sided p-value for standard normal Z statistic."""
    return math.erfc(abs(z_val) / math.sqrt(2.0))


def pval_t(t_val: float, df: float) -> float:
    """Exact two-sided Student-t p-value via smooth trigonometric quadrature."""
    if df <= 0.0 or math.isnan(t_val):
        return float("nan")
    at = abs(t_val)
    if at == 0.0:
        return 1.0
    if df > 2000.0:
        # Cornish-Fisher / normal limit accurate to < 1e-6 for very large df
        z_adj = at * (1.0 - 0.25 / df) / math.sqrt(1.0 + 0.5 * at * at / df)
        return pval_z(z_adj)
    theta0 = math.atan(at / math.sqrt(df))
    half_pi = 0.5 * math.pi
    log_c = math.log(2.0) + math.lgamma(0.5 * (df + 1.0)) - 0.5 * math.log(math.pi) - math.lgamma(0.5 * df)
    exp_pow = df - 1.0

    def integrand(th: float) -> float:
        ct = math.cos(th)
        if ct <= 0.0:
            return 0.0
        lp = log_c + exp_pow * math.log(ct)
        return math.exp(lp) if lp > -700.0 else 0.0

    # Adaptive non-uniform panel splits concentrating resolution near theta0
    span = half_pi - theta0
    width = min(span, 10.0 / math.sqrt(max(df, 1.0)))
    pts = [theta0 + width * (k / 8.0) ** 1.5 for k in range(9)]
    if pts[-1] < half_pi:
        pts.append(theta0 + 0.5 * (pts[-1] + half_pi - theta0))
        pts.append(half_pi)
    pts = sorted(set(min(half_pi, max(theta0, p)) for p in pts))
    return min(1.0, max(0.0, _composite_gl(integrand, pts)))


def pval_pearson_r(r_val: float, df: float) -> float:
    """Exact two-sided p-value for Pearson correlation r with df = n - 2."""
    if df <= 0.0 or abs(r_val) > 1.0:
        return float("nan")
    if abs(r_val) == 1.0:
        return 0.0
    t_eq = r_val * math.sqrt(df / (1.0 - r_val * r_val))
    return pval_t(t_eq, df)


def pval_f(f_val: float, df1: float, df2: float) -> float:
    """Exact upper-tail Snedecor F(df1, df2) p-value via trigonometric beta integral."""
    if df1 <= 0.0 or df2 <= 0.0 or f_val < 0.0:
        return float("nan")
    if f_val == 0.0:
        return 1.0
    if abs(df1 - 1.0) < 1e-12:
        return pval_t(math.sqrt(f_val), df2)
    theta0 = math.atan(math.sqrt(df1 * f_val / df2))
    half_pi = 0.5 * math.pi
    log_c = math.log(2.0) - _log_beta(0.5 * df2, 0.5 * df1)
    a_pow = df2 - 1.0
    b_pow = df1 - 1.0
    mode_th = math.atan(math.sqrt(max(b_pow, 0.0) / max(a_pow, 1e-9))) if a_pow > 0.0 else half_pi

    def integrand(th: float) -> float:
        ct = math.cos(th)
        st = math.sin(th)
        if ct <= 0.0 or st <= 0.0:
            return 0.0
        lp = log_c + a_pow * math.log(ct) + b_pow * math.log(st)
        return math.exp(lp) if lp > -700.0 else 0.0

    # Integrate on the shorter side of mode for optimal precision
    integrate_upper = theta0 >= mode_th or (half_pi - theta0) <= theta0
    lo, hi = (theta0, half_pi) if integrate_upper else (0.0, theta0)
    scale = 1.0 / math.sqrt(max(df1 + df2, 2.0))
    anchors = [lo, hi]
    for frac in (0.02, 0.06, 0.15, 0.30, 0.50, 0.72, 0.88):
        anchors.append(lo + (hi - lo) * frac)
    if lo < mode_th < hi:
        anchors.extend([max(lo, mode_th - 3.0 * scale), mode_th, min(hi, mode_th + 3.0 * scale)])
    breaks = sorted(set(anchors))
    area = min(1.0, max(0.0, _composite_gl(integrand, breaks)))
    return area if integrate_upper else min(1.0, max(0.0, 1.0 - area))


def pval_chi2(chi2_val: float, df: float) -> float:
    """Exact upper-tail chi-square p-value via rational-mapped Gauss-Legendre quadrature."""
    if df <= 0.0 or chi2_val < 0.0:
        return float("nan")
    if chi2_val == 0.0:
        return 1.0
    if abs(df - 1.0) < 1e-12:
        return pval_z(math.sqrt(chi2_val))
    k = 0.5 * df
    x0 = 0.5 * chi2_val
    lgk = math.lgamma(k)
    scale = max(1.0, math.sqrt(k))
    log_scale = math.log(scale)

    def tail_integrand(u: float) -> float:
        if u <= 0.0 or u >= 1.0:
            return 0.0
        one_minus = 1.0 - u
        t = x0 + scale * (u / one_minus)
        lp = (k - 1.0) * math.log(t) - t - lgk + log_scale - 2.0 * math.log(one_minus)
        return math.exp(lp) if lp > -700.0 else 0.0

    # If x0 is far below the mode k-1, integrate [0, x0] directly and subtract from 1
    if x0 < max(0.0, k - 1.0) * 0.85:
        def lower_integrand(t: float) -> float:
            if t <= 0.0:
                return 0.0
            lp = (k - 1.0) * math.log(t) - t - lgk
            return math.exp(lp) if lp > -700.0 else 0.0

        l_breaks = [x0 * (i / 10.0) ** 1.3 for i in range(11)]
        return min(1.0, max(0.0, 1.0 - _composite_gl(lower_integrand, l_breaks)))

    u_breaks = [0.0, 0.02, 0.06, 0.12, 0.22, 0.35, 0.50, 0.65, 0.78, 0.88, 0.94, 0.98, 1.0]
    return min(1.0, max(0.0, _composite_gl(tail_integrand, u_breaks)))


def scipy_cross_check_t(t_val: float, df: float) -> float | None:
    """Optional scipy verification guarded by try...except ImportError."""
    try:
        from scipy import stats  # type: ignore[import-not-found]
        return float(2.0 * stats.t.sf(abs(t_val), df))
    except ImportError:
        return None


# Regex patterns for statistical expressions
_RX_TOTAL_N = re.compile(
    r"(?:\bN\s*=\s*(\d{2,7})\b|\b(?:total\s+(?:sample|cohort|patients|participants)|enrolled|randomized|recruited|included)\s+(?:of\s+)?(?:N\s*=\s*)?(\d{2,7})\b|(?:共纳入|总样本量|入组|随机纳入)\s*(?:N\s*=\s*)?(\d{2,7}))",
    re.I,
)
_RX_ARM_N = re.compile(r"\bn\s*_?\s*[1-9a-zA-Z]?\s*=\s*(\d{1,6})\b")
_RX_PROP_FRAC = re.compile(r"\b(\d{1,6})\s*/\s*(\d{1,6})\s*\(\s*(\d{1,3}(?:\.\d+)?)\s*%\s*\)")
_RX_PROP_PCT = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%\s*\(\s*(\d{1,6})\s*/\s*(\d{1,6})\s*\)")
_RX_EFFECT_CI = re.compile(
    r"\b(OR|aOR|RR|aRR|HR|aHR|IRR|MD|SMD|beta|β|diff(?:erence)?)\s*(?:=|:)?\s*"
    r"([-+]?\d+(?:\.\d+)?)\s*\(\s*95%\s*CI\s*[:,]?\s*\[?\s*([-+]?\d+(?:\.\d+)?)\s*(?:to|,|–|-|~)\s*([-+]?\d+(?:\.\d+)?)\s*\]?"
    r"(?:\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+))?\s*\)",
    re.I,
)
_RX_T = re.compile(
    r"\bt\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*([-+]?\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)",
    re.I,
)
_RX_F = re.compile(
    r"\bF\s*\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*(\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)",
    re.I,
)
_RX_CHI2 = re.compile(
    r"(?:χ²|chi2|chi-square|X2)\s*\(\s*(?:df\s*=\s*)?(\d+(?:\.\d+)?)\s*\)\s*=\s*(\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)",
    re.I,
)
_RX_Z = re.compile(
    r"\b[zZ]\s*=\s*([-+]?\d+(?:\.\d+)?)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)"
)
_RX_PEARSON_R = re.compile(
    r"\br\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*([-+]?0?\.\d+)\s*[,;]\s*[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)",
    re.I,
)
_RX_SENT_SPLIT = re.compile(r"(?<=[.!?。；;])\s+")
_RX_ANY_P = re.compile(r"\b[pP]\s*([<=>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)")
_RX_SIG_CLAIM = re.compile(
    r"(?:\b(?:statistically\s+)?significant(?:ly)?\s+(?:improv|increas|decreas|reduc|higher|lower|associat|differ|favor|effect|better|worse|greater|smaller)|"
    r"\b(?:improv(?:ed|es|ing)?|increas(?:ed|es|ing)?|decreas(?:ed|es|ing)?|reduc(?:ed|es|ing)?|differ(?:ed|s|ing)?|favor(?:ed|s|ing)?)\s+(?:statistically\s+)?significantly\b|"
    r"\breached\s+statistical\s+significance\b|"
    r"显著(?:改善|提高|降低|增加|减少|差异|相关)|差异有统计学意义)",
    re.I,
)
_RX_NONSIG_CLAIM = re.compile(
    r"(?:\b(?:no\s+(?:statistically\s+)?significant|not\s+(?:statistically\s+)?significant|did\s+not\s+differ\s+significantly|non-?significant)\b|"
    r"(?:无显著差异|未见统计学显著|未达显著|差异无统计学意义))",
    re.I,
)
_RX_MEAN_SD = re.compile(
    r"\b([A-Za-z][A-Za-z0-9\-/]{1,22})\s*(?:mean|level|concentration|value|was|is|=|:)?\s*"
    r"(\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(\d+(?:\.\d+)?)\s*(pg/mL|ng/mL|mg/g|mg/dL|mg/L|mmol/L|µg/L|ug/L|U/L|days|hours|min|ms)?",
    re.I,
)
_RX_BARE_THRESH_P = re.compile(r"(?:\b[pP]\s*<\s*0\.05\b|\bNS\b)")


def _excerpt(text: str, start: int, end: int, pad: int = 44) -> str:
    lo = max(0, start - pad)
    hi = min(len(text), end + pad)
    return text[lo:hi].strip()[:136]


def _judge_p_match(op: str, reported_p: float, calc_p: float) -> tuple[str, str]:
    if math.isnan(calc_p):
        return "reporting_gap", "low"
    if op in {"<", "≤"}:
        if calc_p > reported_p * 1.25 and (calc_p - reported_p) > 0.005:
            flip = (reported_p <= 0.05 and calc_p > 0.05) or calc_p > reported_p * 3.0
            return ("verified_flaw", "high") if flip else ("warning_discrepancy", "medium")
        return "verified_sound", "info"
    if op in {">", "≥"}:
        if calc_p < reported_p * 0.80 and (reported_p - calc_p) > 0.005:
            flip = reported_p >= 0.05 and calc_p < 0.05
            return ("verified_flaw", "high") if flip else ("warning_discrepancy", "medium")
        return "verified_sound", "info"
    delta = abs(calc_p - reported_p)
    crosses = (reported_p < 0.05 <= calc_p) or (calc_p < 0.05 <= reported_p)
    if crosses and delta > 0.01:
        return "verified_flaw", "high"
    if delta > max(0.015, 0.25 * max(reported_p, calc_p)):
        return "warning_discrepancy", "medium"
    return "verified_sound", "info"


def audit_statistical_claims(corpus: CaseCorpus) -> tuple[StatAuditRecord, ...]:
    """Run all deterministic statistical, arithmetic, and polarity verifications."""
    records: list[StatAuditRecord] = []
    seq = 0

    def add_rec(
        kind: str,
        span_id: str,
        locator: str,
        snippet: str,
        stated: str,
        computed: str,
        cls_name: str,
        sev: str,
        zh: str,
    ) -> None:
        nonlocal seq
        seq += 1
        records.append(StatAuditRecord(f"CHK-{seq:02d}", kind, span_id, locator, snippet, stated, computed, cls_name, sev, zh))

    # Collect stated total N values across spans
    total_hits: list[tuple[int, SourceSpan]] = []
    for sp in corpus.spans:
        for m in _RX_TOTAL_N.finditer(sp.content):
            val_s = m.group(1) or m.group(2) or m.group(3)
            if val_s and 4 <= int(val_s) <= 2_000_000:
                total_hits.append((int(val_s), sp))
    max_n = max((v for v, _ in total_hits), default=0)

    # 1. Within-span N vs arm-sum conservation
    arm_sums: list[int] = []
    for sp in corpus.spans:
        m_tot = _RX_TOTAL_N.search(sp.content)
        arms = [int(m.group(1)) for m in _RX_ARM_N.finditer(sp.content)]
        if len(arms) >= 2:
            arm_sums.append(sum(arms))
        if m_tot and len(arms) >= 2:
            tot_n = int(m_tot.group(1) or m_tot.group(2) or m_tot.group(3))
            arm_sum = sum(arms)
            loc = f"{sp.rel_file}:{sp.locator}"
            if arm_sum != tot_n:
                add_rec(
                    "sample_conservation", sp.span_id, loc, sp.content[:136],
                    f"N={tot_n}, arms={arms}", f"sum(arms)={arm_sum} (差值={tot_n - arm_sum:+d})",
                    "verified_flaw", "high", "各分组人数之和与声明总样本量 N 不守恒且未对账。",
                )
            else:
                add_rec(
                    "sample_conservation", sp.span_id, loc, sp.content[:136],
                    f"N={tot_n}, arms={arms}", f"sum(arms)={arm_sum}（守恒一致）",
                    "verified_sound", "info", "各分组人数之和与总样本量 N 严格吻合。",
                )
    max_arm_n = max(arm_sums, default=0)
    eff_df_cap = max_arm_n if (max_arm_n > 0 and (max_n == 0 or max_arm_n <= max_n)) else max_n

    # 2. Cross-section sample size conflict (Abstract vs Methods / Results / Table)
    by_sec: dict[str, tuple[int, SourceSpan]] = {}
    for val, sp in total_hits:
        if sp.section in {"abstract", "methods", "results", "table"} and sp.section not in by_sec:
            by_sec[sp.section] = (val, sp)
    if "abstract" in by_sec:
        n_abs, sp_abs = by_sec["abstract"]
        for other_sec in ("methods", "results", "table"):
            if other_sec in by_sec:
                n_oth, sp_oth = by_sec[other_sec]
                if n_abs != n_oth:
                    add_rec(
                        "cross_section_n_conflict",
                        f"{sp_abs.span_id}/{sp_oth.span_id}",
                        f"{sp_abs.rel_file}:{sp_abs.locator} vs {sp_oth.locator}",
                        sp_abs.content[:136],
                        f"Abstract N={n_abs} vs {other_sec} N={n_oth}",
                        f"跨章节差值={n_abs - n_oth:+d}（未在流向中对账）",
                        "verified_flaw",
                        "high",
                        "摘要与正文/方法章节报告的样本量不一致，需补充入组、剔除与失访对账。",
                    )
                    break

    # 3. Per-span deterministic math, CI, exact p-values, polarity, skewness
    for sp in corpus.spans:
        txt = sp.content
        loc = f"{sp.rel_file}:{sp.locator}"

        # 3a. Proportions k/N (pct%) and pct% (k/N)
        props: list[tuple[int, int, float, int, int]] = [
            (int(m.group(1)), int(m.group(2)), float(m.group(3)), m.start(), m.end())
            for m in _RX_PROP_FRAC.finditer(txt)
        ] + [
            (int(m.group(2)), int(m.group(3)), float(m.group(1)), m.start(), m.end())
            for m in _RX_PROP_PCT.finditer(txt)
        ]
        for k_num, n_den, pct_rep, s0, s1 in props:
            if n_den <= 0 or k_num > n_den:
                add_rec(
                    "proportion_arithmetic", sp.span_id, loc, _excerpt(txt, s0, s1),
                    f"{k_num}/{n_den} ({pct_rep}%)", "分子大于分母或分母<=0（数学不可能）",
                    "verified_flaw", "high", "比例分子超过分母或分母非正，属数学不可能。",
                )
                continue
            pct_calc = 100.0 * k_num / n_den
            diff_pp = abs(pct_calc - pct_rep)
            if diff_pp >= 1.0:
                add_rec(
                    "proportion_arithmetic", sp.span_id, loc, _excerpt(txt, s0, s1),
                    f"{k_num}/{n_den} ({pct_rep:.1f}%)", f"复算={pct_calc:.2f}%（偏差={pct_rep - pct_calc:+.2f} pp）",
                    "verified_flaw", "high", "报告百分比与 k/N 复算值偏差 >= 1.0 个百分点，超出舍入误差。",
                )
            elif diff_pp > 0.35:
                add_rec(
                    "proportion_arithmetic", sp.span_id, loc, _excerpt(txt, s0, s1),
                    f"{k_num}/{n_den} ({pct_rep:.1f}%)", f"复算={pct_calc:.2f}%（偏差={pct_rep - pct_calc:+.2f} pp）",
                    "warning_discrepancy", "medium", "报告百分比与 k/N 存在超出常规四舍五入范围的偏差。",
                )
            else:
                add_rec(
                    "proportion_arithmetic", sp.span_id, loc, _excerpt(txt, s0, s1),
                    f"{k_num}/{n_den} ({pct_rep:.1f}%)", f"复算={pct_calc:.2f}%（吻合）",
                    "verified_sound", "info", "报告比例与 k/N 复算一致。",
                )

        # 3b. Effect size + 95% CI ordering, containment, and null polarity
        for m in _RX_EFFECT_CI.finditer(txt):
            metric, est_s, lo_s, hi_s, p_op, p_s = m.groups()
            est, lo, hi = float(est_s), float(lo_s), float(hi_s)
            null_val = 1.0 if metric.upper() in {"OR", "AOR", "RR", "ARR", "HR", "AHR", "IRR"} else 0.0
            breaches: list[str] = []
            if lo > hi:
                breaches.append(f"置信区间下限({lo})大于上限({hi})")
            if not (lo <= est <= hi):
                breaches.append(f"点估计({est})落于 95% CI [{lo}, {hi}] 之外")
            if p_op and p_s:
                pv = float(p_s)
                excludes_null = (lo > null_val) or (hi < null_val)
                if p_op in {"=", "<", "≤"} and pv < 0.045 and not excludes_null:
                    breaches.append(f"声称 p{p_op}{p_s} 显著但 95% CI 跨越无效值 {null_val}")
                if p_op in {"=", ">", "≥"} and pv > 0.055 and excludes_null:
                    breaches.append(f"报告 p{p_op}{p_s} 不显著但 95% CI 未跨越无效值 {null_val}")
            if breaches:
                add_rec(
                    "ci_envelope_check", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                    f"{metric}={est} (95% CI [{lo}, {hi}])", "；".join(breaches),
                    "verified_flaw", "high", "效应量点估计与 95% 置信区间存在包络或无效值极性矛盾。",
                )
            else:
                add_rec(
                    "ci_envelope_check", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                    f"{metric}={est} (95% CI [{lo}, {hi}])", f"满足 {lo} <= {est} <= {hi}（无效值={null_val}）",
                    "verified_sound", "info", "效应量点估计与 95% 置信区间自洽。",
                )

        # 3c. Student t(df) = val, p ...
        for m in _RX_T.finditer(txt):
            df_v, t_v, op, ps = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
            cp = pval_t(t_v, df_v)
            cls_n, sev = _judge_p_match(op, float(ps), cp)
            add_rec(
                "t_test_recomp", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                f"t({df_v:g})={t_v:g}, p{op}{ps}", f"精确双侧 p={cp:.4g}",
                cls_n, sev,
                "精确双侧 t 分布 p 值与报告值存在显著矛盾。" if cls_n == "verified_flaw" else ("t 检验 p 值与复算值略有出入。" if cls_n == "warning_discrepancy" else "t 检验精确双侧 p 值与原文一致。"),
            )
            if eff_df_cap > 0 and df_v >= eff_df_cap:
                add_rec(
                    "df_bound_check", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                    f"t(df={df_v:g}), 样本上界 N={eff_df_cap}", f"df={df_v:g} >= N={eff_df_cap}（受试者层面应满足 df <= N-1 或 N-2）",
                    "verified_flaw", "high", "自由度大于或等于分析/研究样本量 N，非重复测量设计下数学不可能（需核查伪重复或录入错误）。",
                )

        # 3d. Snedecor F(df1, df2)
        for m in _RX_F.finditer(txt):
            d1, d2, fv, op, ps = float(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4), m.group(5)
            cp = pval_f(fv, d1, d2)
            cls_n, sev = _judge_p_match(op, float(ps), cp)
            add_rec(
                "f_test_recomp", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                f"F({d1:g},{d2:g})={fv:g}, p{op}{ps}", f"精确上尾 p={cp:.4g}",
                cls_n, sev,
                "F 检验精确上尾 p 值与报告值矛盾。" if cls_n == "verified_flaw" else "F 检验精确 p 值核验记录。",
            )
            if eff_df_cap > 0 and (d1 + d2) >= eff_df_cap:
                add_rec(
                    "df_bound_check", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                    f"F({d1:g},{d2:g}), N={eff_df_cap}", f"df1+df2={d1 + d2:g} >= N={eff_df_cap}",
                    "verified_flaw", "high", "方差分析自由度之和大于或等于分析/研究样本量 N。",
                )

        # 3e. Chi-square
        for m in _RX_CHI2.finditer(txt):
            df_v, cv, op, ps = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
            cp = pval_chi2(cv, df_v)
            cls_n, sev = _judge_p_match(op, float(ps), cp)
            add_rec(
                "chi2_recomp", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                f"chi2({df_v:g})={cv:g}, p{op}{ps}", f"精确上尾 p={cp:.4g}",
                cls_n, sev,
                "卡方检验精确 p 值与报告值矛盾。" if cls_n == "verified_flaw" else "卡方检验精确 p 值与原文一致。",
            )

        # 3f. Z-test
        for m in _RX_Z.finditer(txt):
            zv, op, ps = float(m.group(1)), m.group(2), m.group(3)
            cp = pval_z(zv)
            cls_n, sev = _judge_p_match(op, float(ps), cp)
            add_rec(
                "z_test_recomp", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                f"z={zv:g}, p{op}{ps}", f"精确双侧 p={cp:.4g}",
                cls_n, sev,
                "Z 检验精确双侧 p 值与报告值矛盾。" if cls_n == "verified_flaw" else "Z 检验精确双侧 p 值与原文一致。",
            )

        # 3g. Pearson r(df)
        for m in _RX_PEARSON_R.finditer(txt):
            df_v, rv, op, ps = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
            cp = pval_pearson_r(rv, df_v)
            cls_n, sev = _judge_p_match(op, float(ps), cp)
            add_rec(
                "pearson_r_recomp", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                f"r({df_v:g})={rv:g}, p{op}{ps}", f"精确双侧 p={cp:.4g}",
                cls_n, sev,
                "Pearson 相关系数精确双侧 p 值与报告值矛盾。" if cls_n == "verified_flaw" else "Pearson 相关系数精确 p 值与原文一致。",
            )

        # 3h. Prose vs p-value polarity contradiction (sentence-level)
        for sent in _RX_SENT_SPLIT.split(txt):
            s_clean = sent.strip()
            if len(s_clean) < 15:
                continue
            p_matches = _RX_ANY_P.findall(s_clean)
            if not p_matches:
                continue
            p_vals = [float(pv) for _, pv in p_matches]
            has_nonsig_claim = bool(_RX_NONSIG_CLAIM.search(s_clean))
            has_sig_claim = bool(_RX_SIG_CLAIM.search(s_clean)) and not has_nonsig_claim
            if has_sig_claim and all(v > 0.05 for v in p_vals) and all(op in {"=", ">", "≥"} for op, _ in p_matches):
                add_rec(
                    "prose_p_polarity", sp.span_id, loc, s_clean[:136],
                    f"声称统计显著但句内 p={p_vals}", "所有报告 p > 0.05（与显著结论相反）",
                    "verified_flaw", "high", "文字结论宣称具有统计学显著性，但同句报告的 p 值均大于 0.05，推断极性直接矛盾。",
                )
            elif has_nonsig_claim and all(v <= 0.05 for v in p_vals) and all(op in {"=", "<", "≤"} for op, _ in p_matches):
                add_rec(
                    "prose_p_polarity", sp.span_id, loc, s_clean[:136],
                    f"声称无显著差异但句内 p={p_vals}", "报告 p <= 0.05（与无差异结论相反）",
                    "verified_flaw", "high", "文字结论声称无统计学显著差异，但所报 p 值 <= 0.05，需核对阈值或修正文字表述。",
                )

        # 3i. Positive-value severe right-skewness indicator (SD >= Mean on non-change measurements)
        if sp.section in {"results", "table", "abstract"}:
            skip_lbls = {"change", "delta", "diff", "difference", "reduction", "gain", "slope"}
            noise_lbls = {"and", "or", "was", "were", "is", "are", "averaged", "mean", "with", "of", "in", "vs", "versus"}
            for m in _RX_MEAN_SD.finditer(txt):
                var_lbl, mu_s, sd_s, unit = m.groups()
                mu_v, sd_v = float(mu_s), float(sd_s)
                if var_lbl.lower() in skip_lbls:
                    continue
                if mu_v > 0.0 and sd_v >= mu_v and (unit or var_lbl.upper() in {"UACR", "CRP", "NT-PROBNP", "BNP", "IL-6", "TNF", "ALT", "AST"}):
                    disp_lbl = "" if var_lbl.lower() in noise_lbls else f"{var_lbl}: "
                    add_rec(
                        "skewness_mean_sd_flag", sp.span_id, loc, _excerpt(txt, m.start(), m.end()),
                        f"{disp_lbl}{mu_s} +/- {sd_s} {unit or ''}".strip(),
                        f"SD/Mean={sd_v / mu_v:.2f} >= 1.0（非负指标高度右偏警戒）",
                        "warning_discrepancy", "medium",
                        "非负连续指标标准差大于等于均值（明显右偏），按 SAMPL 指南不宜仅用 Mean±SD 或未经变换的常规参数检验。",
                    )

        # 3j. Bare threshold-only p < 0.05 / NS reporting
        if _RX_BARE_THRESH_P.search(txt) and not _RX_T.search(txt):
            m_b = _RX_BARE_THRESH_P.search(txt)
            if m_b is not None:
                add_rec(
                    "threshold_only_p", sp.span_id, loc, _excerpt(txt, m_b.start(), m_b.end()),
                    m_b.group(0), "仅报显著性阈值，缺少精确 p 值与 95% 置信区间",
                    "reporting_gap", "medium",
                    "按 SAMPL 规范，应报告精确双侧 p 值、检验统计量/自由度及效应量与 95% CI，而非仅写 p<0.05 或 NS。",
                )

    return tuple(records)
