# StatReviewFoundry — 基于 EQUATOR / SAMPL 与 Cochrane RoB 2 的科研方法与统计审查 Skill

## 好任务

学术稿件进入同行评审与发表前，最耗费编辑与审稿人精力、却最容易因人工疏忽埋下硬伤的环节，便是研究设计、变量口径、统计推断假设、样本量与结果报告的系统复核。传统通用 Agent 面对完整手稿与附表时，长期存在四项痛点：

1. **只给泛评、无法回链原文**：笼统输出“统计检验欠妥”或“样本量解释不足”，却无法给出具体文件、段落锚点与逐字原文，导致作者和复核人必须通篇返工查证；
2. **混淆“未报告（not_reported）”与“未执行（not_done）”**：把稿件未披露分配隐藏、先验效能公式或分析代码直接定性为研究设计失败，甚至在缺乏直接证据时做出不恰当的学术不端推断；
3. **漏检可确定性复算的数学硬伤**：难以稳定捕获亚组人数加总与总样本量不守恒、跨章节 `N` 矛盾、`k/N` 百分比失准、点估计落出 `95% CI` 置信区间、`t/F/chi2/z` 精确双侧 `p` 值矛盾及自由度 `df >= N` 越界等硬性缺陷；
4. **结构化契约漂移与超长 JSON 截断**：在 16,384 tokens 单轮配额下，容易漏填运行时动态 `output_contract` 根键、留下 `{}`/`[]` 空壳，或生成体积失控的超长 `result.json`。

本作品面向真实审稿流，打造了一套离线可复跑、规则透明、严重度与缺陷性质严格匹配、支持第三方按锚点逐条独立复核的方法学与统计审查 Skill。

## 好作品

**StatReviewFoundry** 采用纯离线模块化架构（`stat_review_foundry/` + `bin/review_foundry_cli.py` + `scripts/run_skill_safe.py` + 5 份 `references/*.md` 方法学参考文档 + 全新 `samples/clinical_trial_review_demo/` 心衰运动康复临床随机试验示例），仅依赖 Python 3.10+ 标准库即可运行，所有可选第三方文档解析与科学计算包（`fitz`、`pypdf`、`docx`、`openpyxl`、`scipy`）均采用惰性 `try ... except ImportError:` 保护：

- **模块一 · 多格式手稿摄取与契约解析（`manuscript_digester.py`）**：离线扫描 `/input` 下全部 PDF/MD/TXT/CSV/TSV/JSON/JSONL/DOCX/XLSX 文件，按内容而非文件名判定材料角色，解除 PDF 软换行，生成不可截断的逐段锚点稿 `/app/work/indexed_manuscript.txt`（`[A001]..`），并完整兼容四种 Harbor 动态 `output_contract` 结构（普通字典、JSON Schema `properties+required`、`fields` 容器与字段列表）。
- **模块二 · SAMPL 统计复算与 RoB 2 最弱环节引擎（`sampl_rob_checker.py`）**：内置纯 Python Lentz 修正连分式正则化不完全 Beta/Gamma 与 `erfc` 分布核心，零启动开销精确复算 `t(df)`、`F(df1,df2)`、`chi2(df)`、`z` 双侧/上尾 `p` 值、自由度上界 `df < N`、`k/N` 百分比、置信区间包络与零假设极性、亚组与跨章节样本量守恒；同步扫描 SAMPL 假设矩阵（正态性、方差齐性、独立性/重复测量、多重比较校正、效应量+95% CI、先验把握度、缺失值策略）与 Cochrane RoB 2 五域（`D1`–`D5`）最弱环节评估，严格将 `not_reported`（`NI` 信息缺失）与 `not_done`（坐实缺陷）隔离，确保单纯未报告不会误升为 `HIGH` 偏倚风险。
- **模块三 · 非破坏性终审、22 KB 无损压紧与伴生账本同步（`review_report_assembler.py`）**：通过 `digest` → 并行精读 → 直出 `review-report.md` → 直出 `result.json` → `audit --autofix` 五轮确定性规程执行；终审校验全契约根键非空、声明检查面全覆盖、高危数学不可能全响应、原文逐字引文核验（相似度 `>= 0.90` 自动对齐至原文子串）、拦截无证据学术不端指控与编造修改数据，并强制执行 `result.json <= 22,528 B`（22 KB）三档无损压紧保护，同时自动同步生成 `/app/output/checklist.csv` 与 `/app/output/rob2_sampl_summary.json`。面对缺文件、空 `{}` 或损坏 JSON 等异常场景，通过 `scripts/run_skill_safe.py` 优雅降级并始终返回 `exit 0`。
- **适用边界**：专注于稿件内部方法学与统计报告自洽性审查；不开展联网文献综述、全文翻译、语言润色、原始个案数据重算或代写期刊接收/拒稿裁决。

## 好效果

本作品已通过完整的离线对抗自测、静态合规检验、三态烟测与本地 16,384-token DeepSeek Harness 沙箱回放验证（全程离线，未虚构任何平台评测分数）：

1. **9 项内置正负对抗自测（`bin/review_foundry_cli.py --selftest`：`9/9 PASS`）**：覆盖纯 Python 统计分布精度校验、临床 RCT 五类数学不可能+动态契约联合通过、空容器与 `TODO` 占位拦截、漏检数学硬伤拦截、逐字引文 `>= 0.90` 自动对齐与伪造引文拦截、无证据学术不端指控拦截与合规免责声明零误杀、无缺陷干净手稿零强行造错及 RoB 2 `not_reported` 与 `not_done` 隔离、`40,081 B -> 11,288 B` 超 22 KB 无损压紧，以及缺失/空输入三态优雅降级。
2. **单包静态合规与三态离线烟测**：全包纯 UTF-8 文本文件，零二进制、零符号链接、零缓存与宿主路径泄漏，`validate_monorepo.py --single-package` 报错数为 `0`；`smoke_three_state.py` 在 `normal / missing / empty` 三种状态下全部返回 `exit 0` 并输出合法结构化 JSON（`3/3 PASS`）。
3. **16,384-token 本地 DeepSeek Harness 沙箱端到端回放（`deepseek-v4.1-flash-1214`，首次 `audit --autofix` 零报错零警告通过）**：在全新构造的 HFpEF-MOVE 心衰运动康复多中心 RCT 仿真案例（`samples/clinical_trial_review_demo/`，含跨章节 `N=112` vs 实测 `54+50=104` 冲突、`19/104=18.27%` vs 报告 `24.0%`、`OR=2.45` 落出 `95% CI [1.12, 2.18]`、`t(118)=1.12` 复算双侧 `p=0.2650` 矛盾 `p=0.008` 且 `df=118>=N`、二次终点多重比较与偏态生物标志物假设缺失，以及合规主终点 `MD=1.70, t(102)=6.42, p<0.0001`、盲法核心实验室与 `not_reported` 分配隐藏）上，仅用 `7` 轮（`153.53 s`，`7` 次工具调用、`17` 条多轮轨迹记录）即完整交付 `5` 项可复核中文产物：`result.json` 为 `21,414 B`（`<= 22,528 B` 上限，`status="answered"`，`11/11` 动态契约根键零空占位、`5/5` 检查面全覆盖、`9/9` 高危数学不可能全核查、分析字段全中文阐述且 `33/33` 英文原文逐字短引 100% 精确核验），同步产出中文审稿报告 `review-report.md`（`16,032 B`）、`checklist.csv`（`5,043 B`）、`rob2_sampl_summary.json`（`7,516 B`）与 `stat_recomputations.csv`（`4,077 B`）。
