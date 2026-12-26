---
name: research-methods-stat-audit
description: 对科研论文手稿、PDF 全文及统计附表开展自适应研究设计与方法学统计审查。结合研究设计自动匹配 EQUATOR 规范、SAMPL 统计核查与对应偏倚工具（RCT 用 RoB 2、观察性用 ROBINS-I/STROBE、预测模型查数据泄漏、动物/实验查伪重复），交付可逐条回链原文的中文审查单与严格覆盖动态 output_contract 的 /app/output/result.json（<= 22,528 B）。
---

# 科研方法与统计严谨性审查工作台

## 适用边界与语言原则

- **适用**：输入含稿件正文、PDF、章节文本或汇总附表，要求对研究设计、变量定义、统计方法、样本量与结果报告逐项审查并交付带原文位置、严重度与可执行修改方案的复核清单。
- **不适用**：联网文献检索与综述撰写、全文翻译、语言润色、代替期刊编辑给出录用或拒稿终裁、凭空补算缺失原始数据。
- **语种规范**：审查正文与 `result.json` 分析字段全部采用严谨自然的中文撰写；每条原文逐字短引（`<= 135` 字符）**必须保留源材料原始语种与字符**，严禁翻译或改写原句。

## 渐进式参考手册（疑难情形按需查阅；常规案例读完预检简报与原文即可直接出稿）

| 手册路径 | 查阅场景 |
|---|---|
| `references/design_and_bias_framework.md` | 判定研究设计类型并匹配对应偏倚工具（RoB 2 / ROBINS-I / TRIPOD / ARRIVE / PRISMA）、核查混杂与因果越界 |
| `references/statistical_audit_checklist.md` | 核查变量口径、分布与方差假设（含偏态 `SD >= Mean`）、多重比较、样本效能及确定性统计复算规则 |
| `references/evidence_and_severity_rules.md` | 执行四类引文角色、数字守恒、未报告与未执行隔离、严重度校准、内部冲突与不可核验项处置 |
| `references/contract_and_edge_cases.md` | 绑定四种动态 `output_contract`、处理诚实空数组 `[]`、`status` 映射、22 KB 无损压紧及异常输入降级 |

## 核心审查体系（五轴 + 六类全覆盖）

1. **先识设计、再配工具（严禁将 RCT 专属条款硬套非随机研究）**：
   - 随机对照试验按 **CONSORT + RoB 2 五域最弱环节法则** 审查；观察性/横断面研究按 **STROBE + ROBINS-I** 审查混杂、选择偏倚与因果越界；预测/机器学习按 **TRIPOD/PROBAST** 审查数据泄漏与验证隔离；动物/实验室研究按 **ARRIVE 2.0** 审查实验单元与伪重复；系统综述按 **PRISMA + GRADE** 审查异质性与证据分级。
2. **五大审查轴 + 六类专题覆盖记录**：
   - 必须完整走查 **研究设计、变量定义、统计方法、样本量与检验效能、结果报告与规范** 五大检查轴；同步记录 **事实核验、引用支持、方法设计、统计报告、论证链、学术规范** 六类覆盖状态（`issue_found` / `checked_no_issue` / `not_checked` 并写明原因）。
3. **确定性复算与正文逻辑交叉核验**：
   - 离线复算分组人数之和与总 `N` 守恒、跨章节 `N` 一致性、`k/N` 百分比、效应量点估计与 95% CI 包络及无效值极性、`t/F/chi2/z/r` 精确双侧/上尾 `p` 值、`df < N` 上界；同时核查**文字显著性结论与所报 `p` 值极性是否矛盾**、非负指标 `SD >= Mean` 偏态警示、引言承诺分析是否在结果交付，以及利益冲突与资助披露是否自洽。
4. **三态认知隔离与相称严重度（绝不强行凑错）**：
   - **`verified_flaw`（坐实缺陷）**：原文坐实的方法错配、数据泄漏、因果越界或数学不可能。仅当核心推论失效或算术矛盾时评 `high`，削弱严谨性或仅报 `p < 0.05` 缺区间评 `medium`，细微规范瑕疵评 `low`。
   - **`not_reported`（报告缺失 ≠ 未执行）**：材料未交代分配隐藏、效能推导、缺失机制或代码链接，统一记 `not_reported` + `AUTHOR_INPUT_NEEDED`（`low`/`medium`），**绝不单凭未报告升格为 `high` 或推定学术不端**。
   - **`verified_sound`（核验合规）**：经核对成立的设计与统计做法正面确认；若某审查面或维度确无缺陷，保留诚实空数组 `[]` 与 `checked_no_issue`，绝不编造问题。
   - **方法学修改建议**：严格由已报严重度推导（含 `high` → `major_revision`；仅 `medium` → `minor_revision`；否则 `no_blocking_issues`），声明不替代编辑决策。

## 五步精简执行流（离线 Harbor 约束：64 请求 / 900s / 16,384 tokens）

> **严守执行纪律（防跑偏与轮次耗尽）**：`run_python_or_shell` **仅允许**调用下方 `scan` 与 `finalize --autofix` 两条命令；**严禁**查阅 `/skills/weekly-skill/tools/*.py` 或 `method_audit_core/*.py` 源码，**严禁**执行 `ls`/`grep`/`tail`/`python3 -c` 或自写临时脚本；第 2 步读完后**立即**进入第 3–4 步写出最终产物。

### 第 1 步 · 离线全文摄取、设计识别与统计复算（`scan`）
```bash
python3 /skills/weekly-skill/tools/audit_workbench.py scan --input /input --work /app/work --out /app/output
```
只读解析 `/input` 全部文件（PDF/MD/TXT/CSV/TSV/JSON/JSONL/DOCX/XLSX，按内容判角色），写出完整锚点稿 `/app/work/source_lines.txt`（`[S001]..`）、中文预检简报 `/app/work/audit_brief_zh.md` 及确定性复算表 `/app/output/stat_verification.csv`；正常可读稿件下**绝不在本轮预写空壳 `result.json`**。

### 第 2 步 · 单轮并行精读契约与全文（`read_file`）
单轮并行读取 `/app/work/audit_brief_zh.md` 与 `/app/work/source_lines.txt`（若上下文未提供则同轮读 `/input/case.json` 与 `/input/task.md`）；读完**立即**进入第 3 步，不重复读取 `references/*.md`、CSV 或脚本源码。

### 第 3 步 · 一次性写出中文审查报告（`write_file`）
直接写至 `output_contract` 指定的 Markdown 报告路径（未指定则写 `/app/output/review-report.md`），按六节组织：总体裁决与自适应偏倚总览 → 坐实方法与统计硬伤 → 报告缺失项（与未执行隔离） → 经核验的合规做法 → 五轴与六类覆盖矩阵 → 稿件内部冲突、不可核验项与边界说明。单轮仅写此报告，写完即进第 4 步。

### 第 4 步 · 一次性写出契约完备的紧凑 `result.json`（`write_file`）
一次性写出 `/app/output/result.json`（目标 `10–18 KB`，上限 `22,528 B`），写完**立即**进入第 5 步，切勿反复改写压字节：
- `case_id` 原样复制；覆写 `output_contract` 全部根键，无 `TODO`/`pending` 占位；确无缺陷的列表字段保留诚实空数组 `[]`。
- 完整可读稿件的 `"status"` 写 `"answered"`（若 `output_contract` 显式声明其他枚举则遵从契约）；仅缺材料、无文本扫描件或损毁 JSON 才写 `"partial"` / `"insufficient_input"` / `"failed"`。
- 每条 finding 必含精准定位、原语种逐字短引（`<= 135` 字符）、`quote_role`、缺陷归类、相称严重度与落句修改建议；正面回应第 1 步检出的全部 `verified_flaw` 统计硬伤。

### 第 5 步 · 非阻塞终审校验、22 KB 无损压紧与伴生账本同步（`finalize --autofix`）
```bash
python3 /skills/weekly-skill/tools/audit_workbench.py finalize --input /input --work /app/work --out /app/output --autofix
```
核验 JSON 合法性、对齐 `case_id` 与 `status`、保留诚实空数组、自动贴合相似度 `>= 0.88` 的原文短引、检查数字守恒、无损压紧超 `22,528 B` 的 `result.json`，并同步生成 `/app/output/checklist.csv`、`/app/output/method_bias_summary.json` 及契约声明的伴生文件。返回 `"ok": true` 后**立即停止全部工具调用**并输出简洁中文摘要。

## 离线依赖与异常兜底

纯 Python 3.10+ 标准库即可离线运行（内建 16 节点 Gauss-Legendre 数值求积精确计算 `t/F/chi2/z/r` 尾部概率）；`fitz`、`pypdf`、`docx`、`openpyxl`、`scipy` 均以 `try ... except ImportError:` 保护。遇缺失 `/input`、空 `{}`、损毁 JSON 或纯扫描件时安全降级并退出码 `0`；内置自检 `tools/audit_workbench.py --selftest`，三态烟测入口 `scripts/sk_entry.py`。
