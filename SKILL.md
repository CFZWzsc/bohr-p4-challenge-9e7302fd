---
name: methods-stat-rob2-sampl-reviewer
description: Executes source-bound methodological and biostatistical peer audits on full scientific manuscripts and tables via Cochrane RoB 2, GRADE, and SAMPL rules, delivering pinpoint locator-grounded findings and a compact contract-bound /app/output/result.json.
---

# 科研方法与生物统计学源绑定审查规范（RoB 2 · GRADE · SAMPL）

## 1. 契约路径与硬性边界（先读后写）

- **输入来源**：读取 `/input/case.json`（含 `case_id`、`output_contract` 与审查维度）、`/input/task.md` 及同目录全部稿件/补充表格（PDF/MD/TXT/DOCX/CSV/TSV/XLSX/JSON/YAML）；按真实文本内容判别角色，绝不凭文件名臆断。
- **主交付物**：`/app/output/result.json` 必须完整覆盖 `/input/case.json -> output_contract` 全部根键、原样保留 `case_id`，并维持顶层溯源键 `sources`、`uncertainties`、`change_records`；最终体积严格控制在 **`<= 20,500 B`**（由 `audit --autofix` 无损压紧，绝不删减引文、定位或裁决）。
- **伴生文件**：若 `output_contract` 或任务声明了 `.md` / `.csv` 产物路径，按原文件名落盘于 `/app/output/`；未另行声明时同步生成 `/app/output/methods_review_report.md` 与 `/app/output/review_checklist.csv`。
- **禁用浪费轮次**：禁止浏览或读取 `/skills/weekly-skill/scripts/` 源码，禁止用临时脚本重复解析稿件，所有提取与校验均经由下方两条 CLI 完成。

## 2. 四步低轮次执行流（64 请求 / 900 s 预算）

1. **步骤 1 · 无截断全文索引与统计初检（`index`）**
   ```bash
   python3 /skills/weekly-skill/scripts/run_skill.py index --input /input --work /app/work --output /app/output
   ```
   全量索引正文段落、章节标题、Markdown/CSV/XLSX/DOCX 表格单元与 PDF 页码，运行确定性统计复算（`t`/`F`/`chi2`/`z` 精确 $p$ 值、`df < N`、置信区间包络、`k/N` 百分比与各组人数守恒），写出 `/app/work/indexed_paper.md`、`/app/work/paper_manifest.json` 与 `/app/output/stat_diagnostics.csv`。
2. **步骤 2 · 并行精读契约与全量索引（`read_file`）**
   同一轮并行读取 `/input/case.json`、`/app/work/indexed_paper.md` 与 `/input/task.md`（若存在），核对全部待审维度、预检异常项及 `output_contract` 键型。
3. **步骤 3 · 分轮落盘审查报告与结构化结果（`write_file`）**
   避免单轮超 16,384 tokens：先写出可编辑审查单（`methods_review_report.md` 或契约指定 `.md` 路径），下一轮写出 `/app/output/result.json`。逐条问题必须同时给出精准 `locator`、来自正文或表格的逐字 `quote`、归属类别、严重度及依据、可落地修改或核验动作。
4. **步骤 4 · 非破坏性复核与无损压紧（`audit --autofix`）**
   ```bash
   python3 /skills/weekly-skill/scripts/run_skill.py audit --input /input --work /app/work --output /app/output --autofix
   ```
   校验全契约键、回查正文与表格逐字引文（相似度 `>= 0.90` 自动对齐原文空白差异）、检验 RoB 2 与 GRADE 逻辑、补齐声明的伴生文件并无损压缩至 `<= 20.5 KB`。返回 `"ok": true` 时立即终止工具调用并简洁汇报。

## 3. 方法学与统计裁决铁律

- **Cochrane RoB 2（按结局五域木桶短板）**：针对具体结局分别评价 `randomization`、`deviations`、`missing_outcome`、`measurement`、`selection_reporting`，总体风险严格取五域最差值（Worst-domain floor），**严禁对各域赋分求和**；清晰区分 `not_reported`（未交代，即 `No information`）与 `not_done`（明示未执行）。
- **GRADE 证据确定性（五降三升）**：随机试验起点 `high`、观察性研究起点 `low`，依据偏倚风险、不一致性（核查 $I^2$）、间接性、不精确性（核查 95% CI 跨零/跨 1 与宽度）及发表偏倚执行降级，仅观察性研究无严重降级时可按大效应量、剂量反应、反向混杂升级。
- **SAMPL 五元组与数学硬伤**：核查正态/方差齐性前提检验与参数/非参数选型匹配度；拦截裸写 `NS` 或阈值型 `p < 0.05`（`p < 0.001` 除外）；查验统计量+自由度+精确双侧 $p$ 值+效应量+95% CI+多重比较校正（BH-FDR/Holm）；对倒置或点估计越界 CI、`df >= N`、比例算术矛盾、入组/失访总数不闭合、观察性设计（STROBE）下的因果越界表述标记为坐实缺陷（`verified_flaw`）。
- **五大核心检查面全覆盖**：
  - `study_design`：对照设置、随机化与分配隐藏、设盲角色、试验注册与预设终点、CONSORT/STROBE/PRISMA/ARRIVE 报告规范对齐。
  - `variable_definition`：暴露/结局/协变量口径与测量工具一致性、连续变量切点依据、单位统一与缺失值处理机制。
  - `statistical_method`：检验模型与数据结构及独立性匹配、前提检验、多重比较与重复测量/交互项建模、敏感性分析。
  - `sample_size_power`：先验样本量与把握度依据、效应量来源、入组与各组分析例数闭合及失访剔除流向。
  - `results_reporting`：效应量与 95% CI、精确双侧 $p$ 值、统计量与自由度、正文与补充表格数值逐项自洽。

## 4. 诚实边界与状态裁决表

| 场景或证据状态 | 推荐 `status` / `epistemic_status` | 强制纪律 |
|---|---|---|
| 稿件完整可读且契约键全覆盖 | `complete`（或契约枚举 `answered`/`success`） | 严禁自贬写 `partial`；洁净稿件如实输出 `findings: []` |
| 数学不可能 / 统计矛盾 / 因果越界 | `verified_flaw`（`critical`/`high`） | 必附精准 `locator`、逐字 `quote`、复算值与可执行修改步骤 |
| 稿件未交代程序或报告项缺漏 | `reporting_omission`（`medium`/`low`） | 明确写 `not_reported`，禁混淆为 `not_done` 或指控学术不端 |
| 目录缺失 / 空输入 / 扫描件无文本层 | `missing_input` / `empty_input` / `partial` | 停止脑补，如实登记 `uncertainties` 并正常退出 |

- **严禁捏造缺陷（No Forced Defects）**：若稿件设计严谨、算术自洽且报告完整，必须如实给出 `findings: []` 与 `no_blocking_issues`，绝不为凑条数强行挑错，也绝不编造新原始数据或指责学术不端。
- **离线自检与独立入口**：支持 `oneshot`、`--input/--output`、`--case/--output` 及 `--selftest`（标准输出严格 `<= 2 KB`、错误流 `0 B`）。

## 5. 异常输入处置与交付自检

- **表格与跨页引文**：优先直接复制 `/app/work/indexed_paper.md` 中的正文或表格单元原句；若存在细微空白或连字符差异，`audit --autofix` 将在相似度 `>= 0.90` 时自动对齐并登记于 `change_records`。
- **缺失材料与不可核验边界**：未提供个体级原始数据、分析脚本或外部被引全文时，统一记入 `uncertainties` 并标为不可重算边界，严禁将未提供原始数据判为方法学错误。
- **单轮写盘防截断**：报告与 `result.json` 分两轮写入，不在 JSON 中重复粘贴整篇长报告正文；写完直接执行 `audit --autofix` 验证字节上限与契约完整性。

## 6. 按需参考规范

- `references/rob2_grade_audit_protocol.md`：RoB 2 五域信号判据、木桶短板法则与 GRADE 五降三升量化对照表。
- `references/sampl_and_study_design_checks.md`：SAMPL 五元组、统计复算硬伤清单、CONSORT/STROBE/PRISMA/ARRIVE 核查要点与严重度分级标准。
- 最小可运行示例：`examples/cardiorenal_rct_stat_review/`（演示契约格式、正文/表格双轨定位与统计复算，非正式测评用例）。
