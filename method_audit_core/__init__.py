"""Clean-room statistical & methodological audit engine for scientific manuscripts."""

from .contract_finalizer import (
    BUDGET_BYTES,
    build_scarcity_result,
    run_finalize,
    run_scan,
    run_self_diagnostics,
)
from .corpus_reader import load_case_directory, load_single_case_file
from .design_bias_auditor import evaluate_methodology_and_bias
from .stat_kernel import audit_statistical_claims, pval_chi2, pval_f, pval_pearson_r, pval_t, pval_z

__all__ = [
    "BUDGET_BYTES",
    "audit_statistical_claims",
    "build_scarcity_result",
    "evaluate_methodology_and_bias",
    "load_case_directory",
    "load_single_case_file",
    "pval_chi2",
    "pval_f",
    "pval_pearson_r",
    "pval_t",
    "pval_z",
    "run_finalize",
    "run_scan",
    "run_self_diagnostics",
]
