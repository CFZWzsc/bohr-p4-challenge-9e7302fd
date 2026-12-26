"""Design-adaptive methodological, confounding, leakage, and bias auditing engine.

Automatically classifies the manuscript's actual study design before selecting the
applicable bias framework (RoB 2 ONLY for RCTs; ROBINS-I/STROBE for observational
and cross-sectional designs; TRIPOD/PROBAST for prediction/ML; ARRIVE for animal
or bench experiments; PRISMA for systematic reviews; universal invariants otherwise).
Strictly separates `not_reported` from `not_done` / `verified_flaw`.
"""

from __future__ import annotations

import re
from typing import Any

from .types_spec import (
    BiasDomainRecord,
    CaseCorpus,
    DESIGN_ROUTING_TABLE,
    SignalAssessment,
    SourceSpan,
    StatAuditRecord,
)

_NEGATION_CLAUSE_RX = re.compile(
    r"\b(?:without|not\s+(?:reported|described|stated|performed|conducted|assessed|tested|provided|adjusted|specified|included|evaluated)|"
    r"no\s+(?:formal|a\s+priori|multiplicity|adjustment|correction|power|sample\s+size|blinding|control|imputation|data\s+availability)|"
    r"unadjusted|omitted|absent|lacking)\b|(?:未报告|未说明|未描述|未进行|未校正|未提供|未检验|无先验|未设对照)",
    re.I,
)

_DESIGN_DETECTORS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("systematic_review", re.compile(r"\b(?:systematic\s+review|meta-?analysis|PRISMA|PROSPERO|pooled\s+odds\s+ratio|I2\s*=|heterogeneity)\b|(?:系统综述|荟萃分析|Meta\s*分析)", re.I)),
    ("rct", re.compile(r"\b(?:randomized\s+controlled\s+trial|randomised\s+controlled\s+trial|\bRCT\b|randomly\s+(?:assigned|allocated)|permuted\s+block|1:1\s+randomiz|double-?blind\s+placebo)\b|(?:随机对照试验|随机分组)", re.I)),
    ("prediction_ml", re.compile(r"\b(?:machine\s+learning|deep\s+learning|random\s+forest|xgboost|neural\s+network|cross-?validation|AUROC|AUC\s*=|train(?:ing)?[-/\s]test\s+split|prediction\s+model|TRIPOD)\b|(?:机器学习|交叉验证|训练集|测试集|预测模型)", re.I)),
    ("preclinical_lab", re.compile(r"\b(?:C57BL/6|Sprague-?Dawley|Wistar|mice|rats|zebrafish|cell\s+line|HEK293|technical\s+replicates?|biological\s+replicates?|ARRIVE|IACUC)\b|(?:实验小鼠|大鼠|细胞系|生物学重复|技术重复)", re.I)),
    ("cross_sectional", re.compile(r"\b(?:cross-?sectional\s+(?:study|survey|analysis)|single\s+time\s*point\s+survey|correlational\s+study)\b|(?:横断面研究|横断面调查)", re.I)),
    ("observational", re.compile(r"\b(?:prospective\s+cohort|retrospective\s+cohort|observational\s+(?:study|cohort)|case-?control\s+study|nested\s+case-?control|Cox\s+proportional|STROBE|propensity\s+score|follow-?up\s+cohort)\b|(?:队列研究|病例对照|观察性研究|回顾性队列|前瞻性队列)", re.I)),
    ("simulation_comp", re.compile(r"\b(?:Monte\s+Carlo\s+simulation|numerical\s+simulation|benchmark\s+ablation|synthetic\s+benchmark|ablation\s+study)\b|(?:数值模拟|仿真实验|消融实验)", re.I)),
)

_CAUSAL_OVERCLAIM_RX = re.compile(
    r"\b(?:proves?\s+that|proved\s+that|directly\s+(?:causes?|halts?|reverses?|prevents?|cures?)|"
    r"establishes?\s+a\s+causal|confirms?\s+that\s+.{0,40}\s+(?:reverses?|causes?|halts?|eliminates?))\b|"
    r"(?:直接导致|证实了.*因果关系|证明.*逆转|必然引起)",
    re.I,
)
_CAUSAL_ID_METHOD_RX = re.compile(
    r"\b(?:instrumental\s+variable|Mendelian\s+randomiz|difference-in-differences|regression\s+discontinuity|target\s+trial\s+emulation|directed\s+acyclic\s+graph|\bDAG\b)\b|(?:工具变量|孟德尔随机化|双重差分|断点回归|目标试验模拟)",
    re.I,
)
_LEAKAGE_RISK_RX = re.compile(
    r"\b(?:normalized?\s+(?:the\s+)?(?:entire|full|whole)\s+dataset\s+before|feature\s+selection\s+(?:on\s+the\s+full|prior\s+to\s+split)|"
    r"smote\s+before\s+(?:splitting|cross-?validation)|post-?hoc\s+(?:endpoint|primary|subgroup)|"
    r"treated\s+(?:repeated|technical)\s+replicates?\s+as\s+independent)\b|(?:划分前标准化|全样本特征选择|事后更改主要终点|技术重复当作独立样本)",
    re.I,
)
_SCOPE_EXTRAPOLATION_RX = re.compile(
    r"\b(?:across\s+all\s+(?:adult\s+)?populations?|in\s+all\s+patients?\s+worldwide|universally\s+(?:effective|applicable)|all\s+[A-Z][A-Za-z0-9\-]+\s+phenotypes?)\b|"
    r"(?:适用于所有人群|在全部患者中普遍有效|所有表型均)",
    re.I,
)
_COI_NONE_RX = re.compile(r"\b(?:no\s+conflicts?\s+of\s+interest|no\s+competing\s+interests?)\b|(?:无利益冲突|不存在利益冲突)", re.I)
_COI_INDUSTRY_RX = re.compile(r"\b(?:equity\s+holder|stock\s+options?|patent\s+holder|employee\s+of\s+the\s+sponsor|funded\s+by\s+[A-Z][A-Za-z]+\s+(?:Pharma|Inc|Corp|Bio))\b|(?:持有.*股权|赞助商雇员)", re.I)


def _locate_signal(spans: tuple[SourceSpan, ...], pattern: re.Pattern[str]) -> tuple[SourceSpan | None, SourceSpan | None]:
    """Return (positive_match_span, explicitly_negated_span) inspecting local sentence polarity."""
    pos_hit: SourceSpan | None = None
    neg_hit: SourceSpan | None = None
    for sp in spans:
        m = pattern.search(sp.content)
        if m is None:
            continue
        left_dot = sp.content.rfind(".", 0, m.start())
        right_dot = sp.content.find(".", m.end())
        sentence = sp.content[max(0, left_dot + 1) : (right_dot if right_dot != -1 else len(sp.content))]
        if _NEGATION_CLAUSE_RX.search(sentence):
            if neg_hit is None:
                neg_hit = sp
        else:
            pos_hit = sp
            break
    return pos_hit, neg_hit


def detect_study_design(spans: tuple[SourceSpan, ...]) -> tuple[str, str]:
    """Classify the manuscript's empirical study design from its actual text."""
    prioritized_text = " ".join(s.content for s in spans if s.section in {"abstract", "methods", "body"}) or " ".join(s.content for s in spans)
    for design_key, rx in _DESIGN_DETECTORS:
        m = rx.search(prioritized_text)
        if m is not None:
            return design_key, m.group(0)
    return "unspecified", "未命中明确设计关键词"


def _scan_five_axes_signals(
    design_key: str,
    spans: tuple[SourceSpan, ...],
    stat_records: tuple[StatAuditRecord, ...],
) -> list[SignalAssessment]:
    """Scan all 5 methodological axes + 6 cross-cutting review facets."""
    assessments: list[SignalAssessment] = []

    checklist_rules: tuple[tuple[str, str, str, re.Pattern[str], bool], ...] = (
        ("study_design", "control_and_design", "对照设置与设计匹配", re.compile(r"\b(?:control\s+(?:group|arm)|placebo|comparator|reference\s+stratum|matched\s+control|对照组|参照组)\b", re.I), False),
        ("study_design", "primary_endpoint", "主要终点与假设预先声明", re.compile(r"\b(?:prespecified\s+primary|primary\s+(?:outcome|endpoint)|main\s+outcome|主要终点|主要结局)\b", re.I), False),
        ("variable_definition", "variable_measurement", "暴露/结局/协变量口径与测量工具", re.compile(r"\b(?:defined\s+as|measured\s+(?:by|using|via)|cut-?off|cut-?point|threshold|covariates?|adjusted\s+for|定义为|测量方法|协变量|切点)\b", re.I), False),
        ("variable_definition", "missing_data_strategy", "缺失值机制假设与处理策略", re.compile(r"\b(?:multiple\s+imputation|mmrm|missing\s+(?:at\s+random|completely|data)|complete-?case|intention-to-treat|\bitt\b|last\s+observation|缺失值|多重插补|意向性分析)\b", re.I), False),
        ("statistical_methods", "normality_assumption", "分布假设诊断（正态性/偏态/变换）", re.compile(r"\b(?:shapiro-?wilk|kolmogorov-?smirnov|q-q\s+plot|normality|log-?transform|mann-?whitney|wilcoxon|kruskal-?wallis|median\s*\(?\s*iqr|正态性|非参数检验|对数变换)\b", re.I), False),
        ("statistical_methods", "variance_homogeneity", "方差齐性或异方差稳健处理", re.compile(r"\b(?:levene|bartlett|welch|homoscedastic|robust\s+standard\s+error|sandwich\s+estimator|方差齐性|稳健标准误)\b", re.I), False),
        ("statistical_methods", "independence_clustering", "独立性、重复测量与交互项建模", re.compile(r"\b(?:mixed-?effects?|lmm|gee|repeated\s+measures|multilevel|random\s+intercept|clustered|interaction\s+term|重复测量|混合效应|交互项)\b", re.I), False),
        ("statistical_methods", "multiplicity_control", "多重比较校正（Bonferroni/Holm/FDR/Tukey）", re.compile(r"\b(?:bonferroni|holm|benjamini|hochberg|\bfdr\b|tukey|dunnett|multiplicity|multiple\s+(?:testing|comparisons?)|多重比较|多重检验校正)\b", re.I), True),
        ("statistical_methods", "sensitivity_analysis", "关键结论敏感性分析", re.compile(r"\b(?:sensitivity\s+analys|e-?value|leave-one-out|per-protocol\s+sensitivity|subgroup\s+consistency|敏感性分析)\b", re.I), False),
        ("sample_size_power", "power_derivation", "先验样本量估算与检验效能依据", re.compile(r"\b(?:sample\s+size\s+(?:calculation|estimation)|power\s+(?:calculation|analysis)|80%\s*power|90%\s*power|g\*power|样本量估算|检验效能|把握度)\b", re.I), False),
        ("sample_size_power", "attrition_reconciliation", "入组流向、失访与剔除对账", re.compile(r"\b(?:lost\s+to\s+follow-?up|attrition|dropout|withdrew|excluded\s+due\s+to|flow\s+diagram|失访|脱落|剔除标准)\b", re.I), False),
        ("results_reporting", "effect_size_and_ci", "效应量与 95% 置信区间完整报告", re.compile(r"\b(?:95%\s*ci|confidence\s+interval|cohen|hedges|odds\s+ratio|hazard\s+ratio|mean\s+difference|效应量|置信区间)\b", re.I), False),
        ("results_reporting", "software_reproducibility", "统计软件版本、随机种子与代码公开", re.compile(r"\b(?:R\s+version\s+\d|SPSS|SAS\s+\d|Stata\s+\d|Python\s+3|GraphPad|random\s+seed|code\s+availability|github\.com|zenodo|osf\.io|软件版本|代码可用)\b", re.I), False),
        ("results_reporting", "ethics_and_governance", "伦理审查、知情同意、注册与利益冲突", re.compile(r"\b(?:IRB|ethics\s+committee|Declaration\s+of\s+Helsinki|informed\s+consent|NCT\d{6,}|ISRCTN\d+|ChiCTR\d+|conflict(?:s)?\s+of\s+interest|伦理批件|知情同意|利益冲突)\b", re.I), False),
    )

    for axis, code, label_zh, rx, flag_negated_as_flaw in checklist_rules:
        pos, neg = _locate_signal(spans, rx)
        if pos is not None:
            assessments.append({
                "axis": axis,
                "code": code,
                "label_zh": label_zh,
                "state": "verified_sound",
                "severity": "info",
                "span_id": pos.span_id,
                "detail_zh": f"正文已报告（{pos.rel_file}:{pos.locator}）。",
            })
        elif neg is not None:
            assessments.append({
                "axis": axis,
                "code": code,
                "label_zh": label_zh,
                "state": "verified_flaw" if flag_negated_as_flaw else "not_reported",
                "severity": "medium",
                "span_id": neg.span_id,
                "detail_zh": f"稿件明确说明未执行或未报告（{neg.rel_file}:{neg.locator}），需结合研究设计核实影响。",
            })
        else:
            assessments.append({
                "axis": axis,
                "code": code,
                "label_zh": label_zh,
                "state": "not_reported",
                "severity": "low" if code in {"software_reproducibility", "sensitivity_analysis"} else "medium",
                "span_id": "ABSENT",
                "detail_zh": "提交材料未报告（not_reported ≠ not_done，标 AUTHOR_INPUT_NEEDED，绝不直接推定为未做或学术不端）。",
            })

    # Causal overclaim check for non-RCT or unsubstantiated universal mechanistic leaps
    has_causal_id = any(_CAUSAL_ID_METHOD_RX.search(s.content) for s in spans)
    for sp in spans:
        if sp.section in {"discussion", "abstract", "results"} and _CAUSAL_OVERCLAIM_RX.search(sp.content):
            if design_key in {"observational", "cross_sectional", "prediction_ml", "unspecified"} and not has_causal_id:
                assessments.append({
                    "axis": "study_design",
                    "code": "causal_overclaim",
                    "label_zh": "非因果设计下的因果越界推断",
                    "state": "verified_flaw",
                    "severity": "high",
                    "span_id": sp.span_id,
                    "detail_zh": f"{DESIGN_ROUTING_TABLE[design_key]['label_zh']}在缺乏因果识别策略时使用绝对因果断言（{sp.rel_file}:{sp.locator}）。",
                })
                break

    # Data leakage / post-hoc / pseudoreplication red-flag check
    for sp in spans:
        if _LEAKAGE_RISK_RX.search(sp.content):
            assessments.append({
                "axis": "statistical_methods",
                "code": "data_leakage_or_circularity",
                "label_zh": "数据泄漏 / 事后改终点 / 伪重复风险",
                "state": "verified_flaw",
                "severity": "high",
                "span_id": sp.span_id,
                "detail_zh": f"检出疑似数据泄漏、事后选择或伪重复描述（{sp.rel_file}:{sp.locator}），须逐句核对并降级结论。",
            })
            break

    # Scope extrapolation beyond sample population (argument chain)
    for sp in spans:
        if sp.section in {"discussion", "abstract"} and _SCOPE_EXTRAPOLATION_RX.search(sp.content):
            assessments.append({
                "axis": "results_reporting",
                "code": "scope_extrapolation",
                "label_zh": "论证链超样本范围全称外推",
                "state": "verified_flaw",
                "severity": "medium",
                "span_id": sp.span_id,
                "detail_zh": f"讨论/摘要出现超样本边界的全称外推措辞（{sp.rel_file}:{sp.locator}），建议限定至入组人群与随访期。",
            })
            break

    # COI vs sponsor equity contradiction check
    has_no_coi = any(_COI_NONE_RX.search(s.content) for s in spans)
    ind_span = next((s for s in spans if _COI_INDUSTRY_RX.search(s.content)), None)
    if has_no_coi and ind_span is not None:
        assessments.append({
            "axis": "results_reporting",
            "code": "coi_contradiction",
            "label_zh": "利益冲突声明与资助/股权披露自相矛盾",
            "state": "verified_flaw",
            "severity": "high",
            "span_id": ind_span.span_id,
            "detail_zh": f"稿件同时声明无利益冲突与产业资助/股权关系（{ind_span.rel_file}:{ind_span.locator}）。",
        })

    # Summarize any high statistical flaws onto results_reporting / statistical_methods
    high_stats = [r for r in stat_records if r.classification == "verified_flaw"]
    if high_stats:
        assessments.append({
            "axis": "results_reporting",
            "code": "deterministic_stat_contradictions",
            "label_zh": "确定性统计与算术复算硬伤",
            "state": "verified_flaw",
            "severity": "high",
            "span_id": ",".join(r.span_id for r in high_stats[:4]),
            "detail_zh": f"离线复算检出 {len(high_stats)} 项可确定性证实的算术/CI/p值/自由度/样本量矛盾。",
        })

    return assessments


def _evaluate_adaptive_bias(
    design_key: str,
    spans: tuple[SourceSpan, ...],
    stat_records: tuple[StatAuditRecord, ...],
) -> dict[str, Any]:
    """Apply Cochrane RoB 2 ONLY to RCTs; route other designs to their native bias framework."""
    route = DESIGN_ROUTING_TABLE.get(design_key, DESIGN_ROUTING_TABLE["unspecified"])
    stat_flaw = next((r for r in stat_records if r.classification == "verified_flaw"), None)
    n_flaw = next((r for r in stat_records if r.check_kind in {"sample_conservation", "cross_section_n_conflict"} and r.classification == "verified_flaw"), None)

    def find_rx(pat: str) -> SourceSpan | None:
        rx = re.compile(pat, re.I)
        return next((s for s in spans if rx.search(s.content)), None)

    domains: list[BiasDomainRecord] = []

    if design_key == "rct":
        # Cochrane RoB 2 five domains (strictly for RCT)
        seq_sp = find_rx(r"\b(?:randomiz|random\s+number|permuted\s+block|computer-generated|随机分组)\b")
        con_sp = find_rx(r"\b(?:allocation\s+conceal|sealed\s+opaque|central\s+web|interactive\s+web|分配隐藏)\b")
        domains.append({
            "domain_code": "D1",
            "domain_title_zh": "随机化过程与分配隐藏",
            "judgment": "low" if (seq_sp and con_sp) else "not_reported",
            "epistemic_tag": "reported" if (seq_sp and con_sp) else "not_reported",
            "span_id": seq_sp.span_id if seq_sp else "ABSENT",
            "basis_zh": "随机序列与分配隐藏均已说明。" if (seq_sp and con_sp) else "已提及随机化但分配隐藏机制未报告（not_reported ≠ not_done）。",
        })
        itt_sp = find_rx(r"\b(?:intention-to-treat|intent-to-treat|\bitt\b|modified\s+itt|意向性分析)\b")
        pp_sp = find_rx(r"\b(?:per-protocol\s+only|completers?\s+only|仅纳入完成者)\b")
        domains.append({
            "domain_code": "D2",
            "domain_title_zh": "偏离既定干预与 ITT 分析",
            "judgment": "high" if (pp_sp and not itt_sp) else ("low" if itt_sp else "not_reported"),
            "epistemic_tag": "flaw_flagged" if (pp_sp and not itt_sp) else ("reported" if itt_sp else "not_reported"),
            "span_id": (pp_sp or itt_sp).span_id if (pp_sp or itt_sp) else "ABSENT",
            "basis_zh": "仅做完成者/符合方案分析且缺乏 ITT 敏感性核查。" if (pp_sp and not itt_sp) else ("报告采用意向性分析。" if itt_sp else "依从性与 ITT 策略未报告（not_reported）。"),
        })
        miss_sp = find_rx(r"\b(?:lost\s+to\s+follow-?up|attrition|multiple\s+imputation|mmrm|失访|脱落)\b")
        domains.append({
            "domain_code": "D3",
            "domain_title_zh": "结局数据缺失与样本量守恒",
            "judgment": "high" if n_flaw else ("low" if miss_sp else "not_reported"),
            "epistemic_tag": "flaw_flagged" if n_flaw else ("reported" if miss_sp else "not_reported"),
            "span_id": n_flaw.span_id if n_flaw else (miss_sp.span_id if miss_sp else "ABSENT"),
            "basis_zh": f"存在未对账样本量缺口（{n_flaw.stated_value}；{n_flaw.computed_value}）。" if n_flaw else ("已披露失访/缺失数据处置。" if miss_sp else "失访流向与缺失数据处理未报告。"),
        })
        bld_sp = find_rx(r"\b(?:blinded\s+(?:assessor|evaluator|core-?lab|outcome)|double-?blind|masked\s+outcome|评估者盲法|双盲)\b")
        opn_sp = find_rx(r"\b(?:open-?label|unblinded|开放标签)\b")
        domains.append({
            "domain_code": "D4",
            "domain_title_zh": "结局测量与评估盲法",
            "judgment": "low" if bld_sp else ("some_concerns" if opn_sp else "not_reported"),
            "epistemic_tag": "reported" if (bld_sp or opn_sp) else "not_reported",
            "span_id": (bld_sp or opn_sp).span_id if (bld_sp or opn_sp) else "ABSENT",
            "basis_zh": "结局测量采用盲法评估或中心实验室盲态判读。" if bld_sp else ("开放标签设计，需核验主观结局测量偏倚。" if opn_sp else "评估者盲法未报告。"),
        })
        reg_sp = find_rx(r"\b(?:NCT\d{6,}|ISRCTN\d+|ChiCTR\d+|pre-?registered|临床试验注册)\b")
        domains.append({
            "domain_code": "D5",
            "domain_title_zh": "结果选择性报告与数值完整性",
            "judgment": "high" if stat_flaw else ("low" if reg_sp else "not_reported"),
            "epistemic_tag": "flaw_flagged" if stat_flaw else ("reported" if reg_sp else "not_reported"),
            "span_id": stat_flaw.span_id if stat_flaw else (reg_sp.span_id if reg_sp else "ABSENT"),
            "basis_zh": f"存在坐实的统计复算矛盾（{stat_flaw.record_id}：{stat_flaw.computed_value}）。" if stat_flaw else ("具备前瞻试验注册且未检出算术矛盾。" if reg_sp else "前瞻注册号或预声明 SAP 未报告。"),
        })
    elif design_key in {"observational", "cross_sectional"}:
        # ROBINS-I / STROBE bias domains (zero false RCT randomization/ITT penalties!)
        conf_sp = find_rx(r"\b(?:confound|multivariable|adjusted\s+for|propensity\s+score|DAG|混杂|多因素调整|倾向评分)\b")
        domains.append({
            "domain_code": "B1",
            "domain_title_zh": "混杂控制与协变量选择（ROBINS-I/STROBE）",
            "judgment": "low" if conf_sp else "some_concerns",
            "epistemic_tag": "reported" if conf_sp else "not_reported",
            "span_id": conf_sp.span_id if conf_sp else "ABSENT",
            "basis_zh": "已说明多因素混杂校正策略，仍需核查未测量混杂与对撞因子过度校正。" if conf_sp else "未报告混杂因素控制模型或 DAG 选择依据（not_reported）。",
        })
        sel_sp = find_rx(r"\b(?:inclusion\s+criteria|exclusion\s+criteria|consecutive|eligibility|纳入标准|排除标准)\b")
        domains.append({
            "domain_code": "B2",
            "domain_title_zh": "受试者选择偏倚与暴露时间零点",
            "judgment": "high" if n_flaw else ("low" if sel_sp else "not_reported"),
            "epistemic_tag": "flaw_flagged" if n_flaw else ("reported" if sel_sp else "not_reported"),
            "span_id": n_flaw.span_id if n_flaw else (sel_sp.span_id if sel_sp else "ABSENT"),
            "basis_zh": f"队列样本量跨章节/分组不守恒（{n_flaw.stated_value}）。" if n_flaw else ("已交代纳排标准。" if sel_sp else "纳入排除与随访起点未充分披露。"),
        })
        causal_sp = next((s for s in spans if s.section in {"discussion", "abstract"} and _CAUSAL_OVERCLAIM_RX.search(s.content)), None)
        causal_id = any(_CAUSAL_ID_METHOD_RX.search(s.content) for s in spans)
        domains.append({
            "domain_code": "B3",
            "domain_title_zh": "因果推断边界与过度解读",
            "judgment": "high" if (causal_sp and not causal_id) else "low",
            "epistemic_tag": "flaw_flagged" if (causal_sp and not causal_id) else "reported",
            "span_id": causal_sp.span_id if causal_sp else "CORPUS",
            "basis_zh": "观察性/横断面研究在无因果识别方法支撑下使用了直接因果断言。" if (causal_sp and not causal_id) else "未检出明显超越观察性设计的直接因果断言。",
        })
        domains.append({
            "domain_code": "B4",
            "domain_title_zh": "结果报告完整性与算术自洽性",
            "judgment": "high" if stat_flaw else "low",
            "epistemic_tag": "flaw_flagged" if stat_flaw else "reported",
            "span_id": stat_flaw.span_id if stat_flaw else "CORPUS",
            "basis_zh": f"存在确定性统计/算术硬伤（{stat_flaw.record_id}：{stat_flaw.computed_value}）。" if stat_flaw else "可提取数值复算未见硬性矛盾。",
        })
    else:
        # Prediction/ML, Preclinical/Lab, Systematic Review, Simulation, or Unspecified
        leak_sp = next((s for s in spans if _LEAKAGE_RISK_RX.search(s.content)), None)
        ctrl_sp = find_rx(r"\b(?:baseline|control|validation\s+set|external\s+validation|ablation|PRISMA|ARRIVE|对照|基线|验证集)\b")
        domains.append({
            "domain_code": "M1",
            "domain_title_zh": f"设计合规与对照/验证基准（{route['equator']}）",
            "judgment": "low" if ctrl_sp else "not_reported",
            "epistemic_tag": "reported" if ctrl_sp else "not_reported",
            "span_id": ctrl_sp.span_id if ctrl_sp else "ABSENT",
            "basis_zh": "正文已报告基线/对照或外部验证设置。" if ctrl_sp else "对照或验证基准设置未在材料中充分披露（not_reported）。",
        })
        domains.append({
            "domain_code": "M2",
            "domain_title_zh": "数据泄漏、伪重复与独立性风险",
            "judgment": "high" if leak_sp else "low",
            "epistemic_tag": "flaw_flagged" if leak_sp else "reported",
            "span_id": leak_sp.span_id if leak_sp else "CORPUS",
            "basis_zh": "检出数据泄漏、事后选择或伪重复风险描述。" if leak_sp else "未检出显式数据泄漏或伪重复表述（仍需人工核对实验单元独立性）。",
        })
        domains.append({
            "domain_code": "M3",
            "domain_title_zh": "样本守恒与统计复算自洽性",
            "judgment": "high" if (n_flaw or stat_flaw) else "low",
            "epistemic_tag": "flaw_flagged" if (n_flaw or stat_flaw) else "reported",
            "span_id": (n_flaw or stat_flaw).span_id if (n_flaw or stat_flaw) else "CORPUS",
            "basis_zh": f"存在统计/样本量硬伤（{(n_flaw or stat_flaw).record_id}）。" if (n_flaw or stat_flaw) else "可提取统计表达式复算未见硬性冲突。",
        })

    # Weakest-link floor (not_reported alone NEVER triggers HIGH)
    highs = [d["domain_code"] for d in domains if d["judgment"] == "high"]
    concerns = [d["domain_code"] for d in domains if d["judgment"] == "some_concerns"]
    not_reps = [d["domain_code"] for d in domains if d["judgment"] == "not_reported"]
    if highs:
        overall = "high"
        overall_basis = f"最弱环节法则触发高风险：存在坐实方法/统计缺陷域 {', '.join(highs)}。"
    elif concerns or len(not_reps) >= 2:
        overall = "some_concerns"
        overall_basis = f"无坐实高风险域；因 {', '.join(concerns or not_reps)} 存在疑虑或多项信息未报告（not_reported 严格区别于 not_done）评为中度疑虑。"
    elif not_reps:
        overall = "not_reported"
        overall_basis = f"域 {', '.join(not_reps)} 披露信息不足，需作者补充后再定级。"
    else:
        overall = "low"
        overall_basis = "全部适用偏倚域均未发现坐实缺陷。"

    return {
        "detected_design": design_key,
        "design_label_zh": route["label_zh"],
        "applicable_equator": route["equator"],
        "applicable_bias_tool": route["bias_tool"],
        "overall_risk": overall,
        "weakest_link_basis_zh": overall_basis,
        "not_reported_domains": not_reps,
        "domains": domains,
    }


def evaluate_methodology_and_bias(
    corpus: CaseCorpus,
    stat_records: tuple[StatAuditRecord, ...],
) -> dict[str, Any]:
    """Produce complete design-adaptive methodological & bias diagnostic bundle."""
    design_key, design_cue = detect_study_design(corpus.spans)
    signals = _scan_five_axes_signals(design_key, corpus.spans, stat_records)
    bias_profile = _evaluate_adaptive_bias(design_key, corpus.spans, stat_records)
    bias_profile["design_evidence_cue"] = design_cue
    return {
        "design_key": design_key,
        "design_cue": design_cue,
        "signals": signals,
        "bias_profile": bias_profile,
    }
