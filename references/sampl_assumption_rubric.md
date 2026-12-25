# SAMPL 统计假设与确定性复算审查手册（SAMPL Statistical Assumption & Arithmetic Rubric）

依据医学与科研文献统计报告指南（SAMPL）编制。每项检查均须以中文阐述审查理由，并严格区分**坐实缺陷**（`verified_defect`）与**报告缺失**（`not_reported`）。

## 1. Core Statistical Assumptions Matrix

| Audit Dimension | What to Inspect in Methods & Results | Confirmed Flaw (`verified_defect`) | Reporting Omission (`not_reported`) |
|---|---|---|---|
| Normality & distributional shape | Whether continuous endpoints were tested or visually checked (Shapiro-Wilk, Q-Q plot, skewness) or transformed before parametric tests | Skewed biomarker (e.g., NT-proBNP, CRP, cytokine with SD >= mean) analyzed via unadjusted Student `t`-test or mean +/- SD alone without transformation or justification (`high` / `medium`) | Parametric test used on plausible continuous measure without explicitly naming a normality diagnostic (`low` / `medium`, tag `not_reported`) |
| Homoscedasticity | Whether equal-variance assumptions were checked (Levene, Bartlett) or relaxed (Welch `t`-test, heteroscedasticity-robust SE) | Large arm variance ratio (>4:1) with unequal arm sizes analyzed via pooled-variance `t`-test (`medium`) | Variance check not mentioned when arm SDs are comparable (`low`, `not_reported`) |
| Independence & clustering | Whether repeated measurements, matched pairs, multicenter clusters, or technical replicates are modeled as correlated observations | Repeated measurements from the same subjects or nested biological/technical replicates treated as independent samples inflating `df` (`high`) | Clustering structure ambiguous or multilevel random-effect specification omitted (`medium`, `not_reported`) |
| Variable coding & model alignment | Whether binary, ordinal, count, and time-to-event outcomes match logistic, proportional-odds, Poisson/NB, or Cox models; cutpoint rationale and unit consistency | Count/ordinal/survival outcome forced into linear model violating support, or same variable uses conflicting units across text and tables (`high`) | Categorization threshold rationale or unit conversion factor omitted (`medium`, `not_reported`) |
| Multiplicity adjustment | Family-wise error rate or false discovery rate control across multiple arms, endpoints, timepoints, or subgroups (Holm-Bonferroni, Bonferroni, Benjamini-Hochberg FDR, Tukey, Dunnett) | Numerous exploratory/secondary tests claimed statistically significant at unadjusted `p < 0.05` without multiplicity control or exploratory caveat (`high` for confirmatory claims, `medium` for secondary) | Multiplicity strategy not mentioned when only one prespecified primary test is evaluated (`low`, `not_reported`) |
| Sample size & statistical power | A priori effect size source (pilot/literature/MCID), variance estimate, two-sided `alpha`, target power (`1 - beta`), and anticipated attrition rate | Actual analyzed sample dramatically below stated required sample with no stopping rule or sensitivity analysis, or arm counts fail to sum to total `N` (`high`) | Only final `N` reported without power parameters or effect-size derivation (`medium`, `not_reported`) |

## 2. Deterministic Arithmetic & Inference Verification

StatReviewFoundry automatically recomputes the following quantities offline via `bin/review_foundry_cli.py digest`:

1. **Proportion integrity (`k / N` vs `pct%`)**: Discrepancies exceeding `1.0` percentage point are flagged `CONFIRMED_IMPOSSIBILITY` (`high`); `0.35–1.0 pp` are flagged `MAJOR_DISCREPANCY` (`medium`).
2. **Confidence interval containment & null-value polarity**:
   - Ordered bounds (`lower <= upper`) and point-estimate containment (`lower <= estimate <= upper`) are mathematical necessities. Any violation is `high` (`verified_defect`).
   - Ratio metrics (`OR`, `aOR`, `RR`, `HR`) have null value `1.0`; difference metrics (`MD`, `SMD`, `beta`) have null value `0.0`. A reported `p < 0.05` paired with a 95% CI spanning the null value (or `p > 0.05` with a 95% CI excluding the null) is a `high` contradiction unless clearly explained by exact vs asymptotic methods.
3. **Exact two-sided `p`-values & degrees of freedom**:
   - Recompute exact two-sided `p` for `t(df)`, upper-tail `p` for `F(df1, df2)` and `chi2(df)`, and two-sided `p` for `z`.
   - Any contradiction crossing the `0.05` threshold (e.g., `t(118)=1.12` yields `p=0.2650` vs reported `p=0.008`) is `high` (`verified_defect`).
   - Participant-level `df >= N` (or ANOVA `df1 + df2 >= N`) is mathematically impossible for non-repeated single-observation designs (`high`).
   - Threshold-only reporting (`p < 0.05`, `NS`) without exact `p`-value, test statistic, `df`, effect size, and 95% CI is `medium` per SAMPL.
4. **Cross-section & table conservation**: Verify `Abstract N == Methods N == sum(Table arms) + documented attrition`. Any unexplained gap is `high`.
