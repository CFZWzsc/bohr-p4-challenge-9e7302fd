"""Declarative domain taxonomy, TypedDict schemas, and NamedTuple records."""

from __future__ import annotations

from typing import Any, NamedTuple, TypedDict


class ContractSpec(NamedTuple):
    field_name: str
    field_type: str
    is_required: bool
    path_target: str | None = None
    enum_values: tuple[str, ...] = ()


class SourceSpan(NamedTuple):
    span_id: str
    rel_file: str
    locator: str
    section: str
    content: str


class FileAuditEntry(NamedTuple):
    rel_file: str
    inferred_role: str
    backend: str
    span_count: int
    read_state: str
    remark: str


class CaseCorpus(NamedTuple):
    case_id: str
    raw_case: dict[str, Any]
    task_text: str
    raw_contract: Any
    contract_specs: tuple[ContractSpec, ...]
    facets: tuple[str, ...]
    spans: tuple[SourceSpan, ...]
    file_entries: tuple[FileAuditEntry, ...]
    sections_present: tuple[str, ...]
    notices: tuple[str, ...]


class StatAuditRecord(NamedTuple):
    record_id: str
    check_kind: str
    span_id: str
    locator: str
    snippet: str
    stated_value: str
    computed_value: str
    classification: str  # verified_flaw | warning_discrepancy | verified_sound | reporting_gap
    severity: str  # high | medium | low | info
    explanation_zh: str


class SignalAssessment(TypedDict):
    axis: str
    code: str
    label_zh: str
    state: str  # verified_sound | verified_flaw | not_reported | not_applicable | needs_verification
    severity: str
    span_id: str
    detail_zh: str


class BiasDomainRecord(TypedDict):
    domain_code: str
    domain_title_zh: str
    judgment: str  # low | some_concerns | high | not_reported | not_applicable
    epistemic_tag: str  # reported | not_reported | flaw_flagged | not_applicable
    span_id: str
    basis_zh: str


# Five core review axes required by research methods & statistics review
CORE_FIVE_AXES: tuple[tuple[str, str], ...] = (
    ("study_design", "研究设计审查"),
    ("variable_definition", "变量定义审查"),
    ("statistical_methods", "统计方法审查"),
    ("sample_size_power", "样本量与检验效能审查"),
    ("results_reporting", "结果报告与规范审查"),
)

# Six cross-cutting review facets
SIX_REVIEW_FACETS: tuple[tuple[str, str], ...] = (
    ("factual_verification", "事实核验"),
    ("citation_support", "引用支持"),
    ("method_design", "方法设计"),
    ("statistical_reporting", "统计报告"),
    ("argument_chain", "论证链"),
    ("academic_norms", "学术规范"),
)

# Design-adaptive methodology & reporting guideline routing table
DESIGN_ROUTING_TABLE: dict[str, dict[str, str]] = {
    "rct": {
        "label_zh": "随机对照试验（RCT）",
        "equator": "CONSORT 2025 + SAMPL",
        "bias_tool": "Cochrane RoB 2（五域最弱环节法则）",
        "causal_permitted": "conditional_on_randomization",
    },
    "observational": {
        "label_zh": "观察性研究（队列 / 病例对照 / 回顾性）",
        "equator": "STROBE + SAMPL",
        "bias_tool": "ROBINS-I 混杂与选择偏倚框架",
        "causal_permitted": "no_without_causal_id",
    },
    "cross_sectional": {
        "label_zh": "横断面 / 相关性调查研究",
        "equator": "STROBE + SAMPL",
        "bias_tool": "横断面偏倚与因果越界审查",
        "causal_permitted": "no",
    },
    "prediction_ml": {
        "label_zh": "预测建模 / 诊断与机器学习研究",
        "equator": "TRIPOD+AI / STARD + SAMPL",
        "bias_tool": "PROBAST 与数据泄漏审查",
        "causal_permitted": "no",
    },
    "preclinical_lab": {
        "label_zh": "动物实验 / 基础实验室研究",
        "equator": "ARRIVE 2.0 + SAMPL",
        "bias_tool": "实验单元独立性与伪重复审查",
        "causal_permitted": "conditional_on_control",
    },
    "systematic_review": {
        "label_zh": "系统综述 / 荟萃分析",
        "equator": "PRISMA 2020 + GRADE",
        "bias_tool": "异质性、发表偏倚与证据分级审查",
        "causal_permitted": "depends_on_included_designs",
    },
    "simulation_comp": {
        "label_zh": "数值模拟 / 算法与计算方法研究",
        "equator": "可复现计算实验规范 + SAMPL",
        "bias_tool": "基线可比性、随机种子与消融审查",
        "causal_permitted": "conditional_on_controlled_ablation",
    },
    "unspecified": {
        "label_zh": "研究设计未明确声明（采用通用方法学底线）",
        "equator": "SAMPL 通用统计与报告规范",
        "bias_tool": "通用偏倚、变量与推断自洽审查",
        "causal_permitted": "conservative_unverified",
    },
}

DEFAULT_STATUS_POSITIVE = "answered"
POSITIVE_STATUS_PREFERENCE: tuple[str, ...] = ("answered", "complete", "completed", "success", "ok")
DEGRADED_STATUSES: frozenset[str] = frozenset({"partial", "insufficient_input", "failed", "blocked"})
