# Demo Audit Task: HFpEF-MOVE Cardiopulmonary Exercise Randomized Trial

Review `trial_manuscript.md` and `baseline_outcomes_table.csv` as an independent methodology and biostatistics reviewer:

1. Verify all reported counts, proportions (`k/N`), confidence intervals, test statistics (`t`, `df`), exact two-sided `p`-values, and cross-section/table sample size conservation.
2. Evaluate statistical assumptions under SAMPL guidelines (normality/skewness handling for biomarkers, variance homogeneity, independence, exact `p`-value reporting, effect size + 95% CI, multiplicity adjustment across secondary outcomes, and a priori power justification).
3. Apply Cochrane RoB 2 five-domain (`D1`–`D5`) weakest-link logic, strictly separating `not_reported` disclosures (`AUTHOR_INPUT_NEEDED`) from confirmed `not_done` / `verified_defect` flaws and verified `sound_no_defect` elements.
4. Populate 100% of `/input/case.json -> output_contract` root keys in `/app/output/result.json` (`<= 22,528 B`) alongside `/app/output/review-report.md` and deterministic companion ledgers.
