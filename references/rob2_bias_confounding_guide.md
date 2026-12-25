# Cochrane RoB 2 最弱环节逻辑、偏倚分类与 EQUATOR 指南（RoB 2 & EQUATOR Guide）

## 1. 严格区分「未报告（`not_reported`）」与「未执行（`not_done`）」

自动化同行评审最常见的误判，是把稿件未提及某项方法步骤等同于研究者在实验中未执行该步骤。分析叙述均用中文输出，原文短引保持源语种。

- **`not_reported` (`reporting_omission` / RoB 2 signaling `NI = No Information`)**: The supplied text does not state how a procedure was performed (for example, allocation concealment mechanism or power derivation is absent). Severity is typically `medium` or `low`, paired with `AUTHOR_INPUT_NEEDED`. It **never** triggers a `HIGH` risk-of-bias judgment on its own and **never** supports an allegation of misconduct.
- **`not_done` / `verified_defect`**: The manuscript explicitly describes a flawed procedure (e.g., alternating allocation by birth date, per-protocol-only exclusion of non-adherent subjects without ITT sensitivity, or an unreconciled mathematical impossibility). Severity matches inferential impact (`high` when core conclusions are compromised).
- **`sound_no_defect`**: The design or statistical step is explicitly reported and methodologically appropriate. Record transparently in coverage tables; never invent defects to inflate finding counts.

## 2. Cochrane RoB 2 Five-Domain Weakest-Link Algorithm

Evaluate randomized trials (and adapt signaling domains for observational cohorts using ROBINS-I / STROBE criteria) across five domains:

| Domain | Core Signaling Focus | `LOW` | `SOME_CONCERNS` / `not_reported` | `HIGH` (`verified_defect`) |
|---|---|---|---|---|
| **D1: Randomization process** | Random sequence generation, allocation concealment, baseline balance | Both sequence generation and concealed allocation clearly described | Sequence mentioned without allocation concealment -> mark `not_reported` (`NI`) | Predictable allocation (date, alternation) or severe unadjusted baseline imbalance |
| **D2: Deviations from intended interventions** | Participant/personnel awareness, adherence, ITT vs per-protocol analysis | Blinding and ITT (or modified ITT) clearly maintained | Open-label design with objective adherence protocol or adherence `not_reported` | Per-protocol / completer-only exclusion of post-randomization dropouts without ITT sensitivity |
| **D3: Missing outcome data** | Completeness of follow-up, arm conservation, differential attrition, imputation | Complete follow-up or <5% balanced attrition with valid MI/MMRM | Attrition rate or missingness mechanism `not_reported` | Unreconciled participant loss (e.g., `N` != arm sum) or >15% imbalanced dropout with naive LOCF/complete-case |
| **D4: Measurement of the outcome** | Assessor blinding, validated instruments, identical ascertainment across arms | Blinded outcome assessor / core-lab adjudication or objective hard endpoint | Open-label subjective scale without confirmed blinded adjudication | Unblinded subjective assessment where knowledge of intervention directly biases scoring |
| **D5: Selection & integrity of reported result** | Prospective trial registration, prespecified primary outcome, numeric consistency | Registered protocol matches primary endpoint & statistics verify cleanly | Protocol registration or SAP `not_reported` | Endpoint switching, cherry-picked subgroups presented as primary, or confirmed math contradictions |

### Weakest-Link Overall Aggregation Rule
1. **`HIGH`** if **any** domain (`D1`–`D5`) has a confirmed `HIGH` methodological or statistical breach (never triggered solely by a single `not_reported` domain).
2. **`SOME_CONCERNS`** if no domain is `HIGH`, and at least one domain is `SOME_CONCERNS` OR two or more domains are `not_reported` (`NI`), accompanied by an explicit caveat separating missing disclosure from flawed conduct.
3. **`LOW`** only when all five domains satisfy `LOW` criteria with verbatim textual evidence.

## 3. Confounding & Observational Bias Checklist

For non-randomized studies (cohort, case-control, cross-sectional, ecological):
- **Design-claim match**: Cross-sectional or observational designs claiming causal efficacy ("proves", "causes", "reduces risk by") without causal identification (e.g., target trial emulation, IV, DiD) -> `high` (`verified_defect`).
- **Confounding control**: Inspect directed acyclic graph (DAG) or prespecified confounder set, collider/mediator over-adjustment, and unmeasured confounding sensitivity (e.g., E-value).
- **Selection & immortal-time bias**: Verify eligibility alignment with time-zero (`t0`) and exclusion criteria applied uniformly across exposure groups.

## 4. EQUATOR Reporting Frameworks & Governance

Match manuscript study type to its EQUATOR checklist:
- Randomized trials -> **CONSORT** (participant flow diagram, allocation concealment, registration ID, harms).
- Observational studies -> **STROBE** (eligibility, confounder selection, missing data handling, sensitivity analyses).
- Systematic reviews -> **PRISMA** (search strings, duplicate screening, RoB tool, heterogeneity `I^2`).
- Animal preclinical studies -> **ARRIVE** (experimental unit, blinding, randomization, sample size justification).
- Governance disclosures (IRB/ethics approval, informed consent, COI, funding, data/code availability, software versions): record absent disclosures as `not_reported` (`low`/`medium`), flag direct internal contradictions (e.g., "no conflicts" alongside sponsor equity ownership) as `high`.
