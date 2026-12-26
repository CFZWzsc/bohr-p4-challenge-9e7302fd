# 示例审查任务：夜间尿钠钾比值与慢性肾脏病进展前瞻性队列研究

请作为独立的方法学与生物统计审稿人，审查同目录的 `ckd_cohort_manuscript.md` 与 `cohort_outcomes_table.csv`：

1. 识别研究设计类型（观察性队列研究），匹配 STROBE / ROBINS-I 与 SAMPL 规范（避免误套 RCT 专属条款）。
2. 逐项复算样本量守恒、跨章节 `N` 一致性、`k/N` 百分比、效应量与 95% CI 包络、精确双侧/上尾 `p` 值、自由度上界 `df < N` 以及正文显著性结论与 `p` 值极性。
3. 核查偏态生物标志物（如 UACR `SD >= Mean`）的参数检验前提、多二次终点的多重比较校正、混杂控制与因果越界表述。
4. 严格隔离坐实缺陷（`verified_flaw`）、报告缺失（`not_reported`，非 `not_done`）与合规做法（`verified_sound`），写出中文审查报告 `/app/output/review-report.md` 及覆盖全部契约根键的 `/app/output/result.json`（`<= 22,528 B`）。
