"""StatReviewFoundry: clean-room research methods, SAMPL, and RoB 2 audit engine."""

from __future__ import annotations

from .manuscript_digester import (
    ContractField,
    DigestedCorpus,
    LineAnchor,
    ManuscriptDigester,
    extract_contract_fields,
)
from .review_report_assembler import (
    AuditDiagnostic,
    CompactionOutcome,
    ReviewReportAssembler,
    emit_scarcity_fallback,
    run_foundry_selftest,
)
from .sampl_rob_checker import (
    ExactDistributions,
    Rob2DomainRisk,
    Rob2Assessment,
    SamplRobChecker,
    StatCheckFinding,
    StatCheckVerdict,
)

__version__ = "1.0.0"

__all__ = [
    "AuditDiagnostic",
    "CompactionOutcome",
    "ContractField",
    "DigestedCorpus",
    "ExactDistributions",
    "LineAnchor",
    "ManuscriptDigester",
    "ReviewReportAssembler",
    "Rob2Assessment",
    "Rob2DomainRisk",
    "SamplRobChecker",
    "StatCheckFinding",
    "StatCheckVerdict",
    "__version__",
    "emit_scarcity_fallback",
    "extract_contract_fields",
    "run_foundry_selftest",
]
