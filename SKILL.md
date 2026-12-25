---
name: stat-review-foundry
description: 面向科研手稿、PDF 全文与结果附表执行溯源型研究方法学与统计合规审核（EQUATOR / SAMPL 与 Cochrane RoB 2 最弱环节框架）。当任务要求逐项排查实验设计、变量口径、参数假设、样本效能、统计运算自洽性并输出可复核审稿报告与契约齐全的 /app/output/result.json（<= 22,528 B）时触发。
---

# StatReviewFoundry：科研方法学与统计合规审核工作台

## 1. 适用场景与禁区边界

- **触发情形**：`/input` 提供科研稿件正文、PDF、章节文本或汇总数据表，要求依据 EQUATOR 报告规范（CONSORT / STROBE / PRISMA / ARRIVE）、SAMPL 统计准则与 RoB 2 偏倚框架产出可独立复核的逐条审查单。
- **严禁触发**：外部文献检索与综述撰写、全文互译、纯语言润色、代替期刊编辑下达录用或拒稿终审，或在缺失原始个体数据时凭空重算未提供数据集。
- **中文产出与原文保真要求**：`/app/output/review-report.md` 全部正文及 `/app/output/result.json` 内的分析说明、缺陷阐述、修改建议与局限陈述**必须使用清晰、严谨的中文撰写**；每条 `verbatim_quote`（逐字引文）**必须原样保留源材料语种**（英文手稿保留英文原句，中文手稿保留中文原句，严禁翻译或改写引文）。

## 2. 渐进式参考文档索引

| 参考模块 | 查阅时机 |
|---|---|
| `references/sampl_assumption_rubric.md` | 核验正态性、方差齐性、观测独立性、精确 `df`/双侧 `p`、效应量与 95% CI、多重检验校正及效能估算 |
| `references/rob2_bias_confounding_guide.md` | 执行 RoB 2 五域（`D1`–`D5`）最弱环节判定、严格隔离 `not_reported` 与 `not_done`、核查混杂与 EQUATOR 声明 |
| `references/evidence_quote_provenance.md` | 规范原文锚点与短引角色（<=140 字符）、数值守恒核查、稿件内冲突及不可核验项处理 |
| `references/contract_binding_schema.md` | 绑定四种动态 `output_contract`、执行 `result.json <= 22,528 B` 预算守护及诚实 `status` 映射 |
| `references/adversarial_failure_playbook.md` | 应对缺节、无文本层扫描 PDF、损毁 JSON、图表不可读或轮次预算紧张的降级处置 |

## 3. 核心审查方法论（EQUATOR / SAMPL + RoB 2）

1. **五维核心审查轴 + 六类专题覆盖记录**：
   - 完整覆盖 **研究设计、变量口径、统计方法与假设、样本量与检验效能、结果报告与规范** 五大检查轴；同时记录 **事实核验、引用支持、方法设计、统计报告、论证链、学术规范** 六类覆盖状态（`issue_found` / `checked_no_issue` / `not_checked` 附明原因）。
2. **SAMPL 统计假设与确定性复算审核**：
   - **前提假设**：核对连续指标正态性诊断（Shapiro-Wilk / Q-Q / 偏度）、方差齐性检验（Levene / Bartlett / Welch 校正）以及重复测量或聚类样本的独立性建模。
   - **精确运算与区间**：复算 `k/N` 百分比、效应量点估计是否落入 `95% CI` 且零假设极性匹配 `p` 值、精确自由度上界（`df < N`）及 `t/F/chi2/z` 双侧精确 `p` 值；仅报阈值 `p < 0.05` 而缺精确 `p` 与区间记 `medium`。
   - **多重比较与样本守恒**：核查多臂或多终点是否采用 Bonferroni / Holm / BH-FDR / Tukey 校正，核验先验效能推导及分组人数加总与总 `N` 守恒。
3. **RoB 2 最弱环节逻辑与三态认知隔离（严禁混淆 `not_reported` 与 `not_done`）**：
   - 依序评估 `D1`（随机化与分配隐藏）、`D2`（偏离预期干预与 ITT 分析）、`D3`（结局数据缺失与失访流向）、`D4`（结局测量与评估盲法）、`D5`（报告结果选择与数值自洽性）。
   - **最弱环节汇总**：仅当至少一域坐实 `HIGH` 方法缺陷或统计矛盾时总评为 `high`；无 `HIGH` 但存在 `some_concerns` 或两域以上 `not_reported`（`NI`）时总评 `some_concerns`；五域均满足低偏倚证据方为 `low`。
   - **严守三态划分**：`verified_defect`（坐实的方法缺陷或数学不可能）、`not_reported`（稿件未披露，标 `AUTHOR_INPUT_NEEDED`，绝不单凭未报告判 `high` 或指责学术不端）、`sound_no_defect`（核验合规做法，绝不强行凑错）。

| 审查信号 | 三态归类 | 推荐严重度 | 处置要点 |
|---|---|---|---|
| `k/N` 失准、点估计落出 95% CI、`t/F/chi2` 复算 `p` 矛盾、`df >= N`、分组和 != `N` | `verified_defect` | `high` | 逐字摘引原文、列出复算公式、提出可核对修正步骤 |
| 观察性设计下因果定论、多终点无校正却做确证性宣称 | `verified_defect` | `high` | 双侧摘引设计与结论句、要求降级表述或补充多重校正 |
| 仅报 `p < 0.05` 缺精确值/区间、偏态指标缺正态检验或变换说明 | `verified_defect` / `not_reported` | `medium` | 指明缺失的 SAMPL 要素及具体统计补救措施 |
| 未交代分配隐藏、先验把握度参数、软件版本或代码共享声明 | `not_reported` | `low` / `medium` | 标 `AUTHOR_INPUT_NEEDED` 与 RoB 2 `NI`，严禁推断为未做或造假 |
| 前瞻注册、伦理批件、盲法评估及复算吻合的主终点结果 | `sound_no_defect` | `info` | 在覆盖矩阵中正面确认，不人为编造缺陷 |

## 4. 五轮确定性执行规程（防截断、零冗余）

严格运行于离线 Harbor 约束内（64 请求 / 900 秒 / 单次 16,384 tokens；`/input` 只读）。
**命令纪律**：`run_python_or_shell` **仅允许**调用下方两条 CLI 命令（禁加 `| tail` 等管道、禁跑 `ls`/`cat`/`grep`/`python3 -c`、严禁翻阅 `/skills/weekly-skill/bin/*.py` 或 `stat_review_foundry/*.py` 源码）。

### 第 1 轮 · 离线多格式摄取与精确复算（`digest`）
```bash
python3 /skills/weekly-skill/bin/review_foundry_cli.py digest --input /input --work /app/work --out /app/output
```
按真实内容无截断解析 `/input` 全部文件（PDF/MD/TXT/CSV/TSV/JSON/JSONL/DOCX/XLSX），生成逐段锚点稿 `/app/work/indexed_manuscript.txt`（`[A001]..`）、精简审核简报 `/app/work/audit_brief.md`（内嵌原样 `output_contract`、`case_id`、确定性复算异常、SAMPL 矩阵与 RoB 2 预评估）、`/app/output/stat_recomputations.csv` 及初始兜底 `/app/output/result.json`。

### 第 2 轮 · 单轮并行精读材料与契约（`read_file`）
单轮并行读取 `/app/work/audit_brief.md` 与 `/app/work/indexed_manuscript.txt`（若上下文未含则同步读 `/input/case.json` 与 `/input/task.md`），读毕**立即**进入第 3 轮，不浪费轮次列目录或探源码。

### 第 3 轮 · 直出中文审稿报告（`write_file`）
**一次性**写出中文方法学审稿报告 `/app/output/review-report.md`（切勿同轮写两个大文件，**严禁反复重写调整字数**；本报告无字节上限，写完即进第 4 轮），按六节组织：
1. **总体裁决与 RoB 2 最弱环节总览**（按严重度统计；方法学建议仅由严重度推导：`major_revision` / `minor_revision` / `no_blocking_issues`，声明不替代期刊编辑终审）；
2. **坐实的方法学与统计硬伤（`verified_defect`）**（逐条含锚点定位、原语种逐字引文、复算对照、严重度与可执行修改方案）；
3. **报告缺失项（`not_reported`，与 `not_done` 严格隔离）**（SAMPL、RoB 2 `NI` 与 EQUATOR 需作者补充项）；
4. **经核验的规范做法（`sound_no_defect`）**；
5. **五轴与六类检查面覆盖矩阵**；
6. **稿件内部冲突、不可核验项与审查边界**（数值冲突双侧原句并列，不擅自取舍）。

### 第 4 轮 · 直出契约完备的紧凑结构化结果（`write_file`）
**一次性**写出 `/app/output/result.json`（目标 `10–18 KB`，分析文本用中文、引文保原文）：
- `case_id` 从 `/input/case.json` 原样复制；**100% 实质填满 `output_contract` 全部根键**（可读稿件严禁出现空 `""`/`[]`/`{}` 或 `TODO`/`pending` 占位）。
- **状态字段规范**：当稿件完整可读时，`"status"` 填写 `"answered"`（若 `output_contract` 显式声明了其他枚举词，则严格遵从契约枚举）；仅在输入缺失、扫描件无文本或 JSON 损坏时如实填 `"partial"` / `"insufficient_input"` / `"failed"`。
- 逐条正面回应第 1 轮检出的 `CONFIRMED_IMPOSSIBILITY` 及全部声明 `review_facets`，短引控制在 `<= 140` 字符，不在 JSON 内重复长篇报告正文。
- **严禁手工反复改写压缩字节**：写完一次后**立即**进入第 5 轮 `audit --autofix`！

### 第 5 轮 · 非破坏性校验、22 KB 无损压紧与伴生账本同步（`audit --autofix`）
```bash
python3 /skills/weekly-skill/bin/review_foundry_cli.py audit --input /input --work /app/work --out /app/output --autofix
```
核查 JSON 合法性、`case_id`、全契约根键与路径产物非空、自动对齐 `status` 至契约枚举（默认 `"answered"`）、引文相似度 `>= 0.90` 自动贴合原句、自动将超 `22,528 B` 的 `result.json` 无损压紧至预算内，并同步写出 `/app/output/checklist.csv` 与 `/app/output/rob2_sampl_summary.json`。
- stdout 返回 `"ok": true` 时**立即停止全部工具调用**，直接输出简洁中文总结；若 `"ok": false` 仅针对 `hard_errors` 一次修补并重跑。

## 5. 异常降级与离线依赖

- **异常兜底**：缺 `/input`、空 `{}`、损毁 JSON 或无文本扫描 PDF 均安全降级并 `exit 0`，记录于 `missing_information`/`uncertainty`/`errors`，不臆测未读内容。
- **离线运行**：纯 Python 3.10+ 标准库（内建 Lentz 修正连分式 `t`/`F`/`chi2` 与 `erfc` `z` 分布）；`fitz`、`pypdf`、`docx`、`openpyxl`、`scipy` 全部惰性封装于 `try ... except ImportError:`；自检命令 `bin/review_foundry_cli.py --selftest`，三态安全入口 `scripts/run_skill_safe.py --case <path> --output <result.json>`。
