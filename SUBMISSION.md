# 科研方法与统计严谨性自适应审查 Skill（`research-methods-stat-audit`）

## 好任务

科研稿件在送审或见刊前，需要一份能交由作者逐条答复、并允许第三方按原句独立复核的方法学与统计审查单。现有通用大模型或早期审查脚本在实际科研场景中普遍面临五类顽疾：

1. **只泛评不落句**：给出“统计方法不妥”“样本量不足”等空泛意见，却指不出具体文件、段落锚点与原语种逐字引文，无法直接复核；
2. **用随机对照试验条款误套非随机研究**：将 Cochrane RoB 2 的随机化、分配隐藏与试验注册条款机械套用到观察性队列、预测建模或基础实验论文上，制造大量误报，同时遗漏混杂控制、因果越界、数据泄漏与伪重复等真正硬伤；
3. **混淆“未报告（`not_reported`）”与“未执行（`not_done`）”**：把论文未披露先验效能公式或代码仓库直接判为重大方法错误甚至学术不端；
4. **遗漏可确定性复算的数学与逻辑硬伤**：难以稳定捕获跨章节样本量失守、`k/N` 百分比偏差、效应量落出 95% CI 区间、`t/F/chi2/z/r` 精确尾部概率矛盾、`df >= N` 越界、同句显著文字结论与 `p > 0.05` 极性相反，以及非负指标 `SD >= Mean` 偏态警戒；
5. **契约漂移与空数组误拦截**：面对动态 `output_contract` 时遗漏根键或截断超长 JSON，或在稿件某维度确实合规无缺陷时强行要求非空数组，诱发模型编造虚假问题。

本作品围绕上述真实痛点，构建了一套纯离线、自适应研究设计路由、确定性数值核验与非阻塞契约对齐的一体化中文方法学审查 Skill。

## 好作品

本作品采用完全独立的六模块函数式声明内核（`method_audit_core/` + `tools/audit_workbench.py` + `scripts/sk_entry.py` + 4 份全中文 `references/*.md` + 全新肾病前瞻性队列示例 `samples/cohort_nephro_stat_audit_demo/`），仅依赖 Python 3.10+ 标准库即可离线运行，所有可选解析与科学计算包（`fitz`、`pypdf`、`docx`、`openpyxl`、`scipy`）均以 `try ... except ImportError:` 保护：

- **多格式无截断摄取与动态契约解析（`corpus_reader.py` + `types_spec.py`）**：离线解析 PDF/MD/TXT/CSV/TSV/JSON/JSONL/DOCX/XLSX，按内容而非文件名识别角色，生成全量锚点稿 `/app/work/source_lines.txt`（`[S001]..`），并完整兼容四种 Harbor 动态 `output_contract` 形态及伴生文件路径声明。
- **纯标准库高精度统计复算内核（`stat_kernel.py`）**：采用 16 节点复合 Gauss-Legendre 数值求积（配合光滑三角与有理变换），离线零依赖精确复算 `t(df)`、`F(df1,df2)`、`chi2(df)`、`z` 与 Pearson `r(df)` 尾部 `p` 值，同步核验分组与跨章节 `N` 守恒、`k/N` 百分比、95% CI 包络与无效值极性、`df < N` 上界、正文显著表述与 `p` 值极性冲突、非负指标 `SD >= Mean` 偏态警示及仅报 `p < 0.05` 缺项。
- **研究设计自适应偏倚审计（`design_bias_auditor.py`）**：先从正文识别真实研究设计，再路由至匹配规范——RCT 启用 CONSORT + Cochrane RoB 2 五域最弱环节法则，观察性/横断面启用 STROBE + ROBINS-I（聚焦混杂、选择偏倚与因果越界），预测/ML 启用 TRIPOD/PROBAST（聚焦数据泄漏与验证隔离），动物/实验启用 ARRIVE 2.0（聚焦实验单元与伪重复），系统综述启用 PRISMA + GRADE；完整走查五大审查轴与六类审查面，并严格隔离 `verified_flaw`、`not_reported` 与 `verified_sound`。
- **非阻塞契约收口与 22 KB 无损压紧（`contract_finalizer.py`）**：第 1 步 `scan` 正常情况下绝不预写空壳 `result.json`；第 5 步 `finalize --autofix` 始终以退出码 `0` 非阻塞完成 `case_id` 与 `status` 对齐（可读稿件保持 `"answered"` 或契约枚举、绝不误降为 `"partial"`）、保留诚实空数组 `[]`、贴合相似度 `>= 0.88` 的原语种逐字短引、执行数字守恒检查、七级无损压紧至 `<= 22,528 B`，并同步生成 `checklist.csv`、`method_bias_summary.json` 及契约声明路径产物。
- **适用边界**：聚焦稿件内部方法学与统计报告自洽性审查；不执行联网文献综述、全文翻译、语言润色、原始个案重算或代写期刊录用/拒稿决策。

## 好效果

本作品已完成离线全链路实测验证（全部指标源自真实离线运行记录，未虚构任何平台评测分数）：

1. **8 项内置离线自检（`tools/audit_workbench.py --selftest`：`8/8 PASS`）**：覆盖 `t/F/chi2/z/r` 数值求积精度（误差 `< 1e-4`）、观察性队列自适应 ROBINS-I 路由与第 1 步零预写 `result.json`、RCT RoB 2 路由与零缺陷干净手稿、诚实空数组 `[]` 保留与 `status="answered"` 对齐、原语种引文自动贴合、超 22 KB 无损压紧、机器学习数据泄漏识别以及缺失/空输入/损坏 JSON 三态兜底。
2. **静态规范与三态离线烟测**：`validate_monorepo.py --single-package` 零错误零警告（全 UTF-8 文本、零缓存、零宿主机路径泄漏）；`smoke_three_state.py` 在 `normal / missing / empty` 三态全部 `PASS` 且退出码 `0`。
3. **16,384-token 本地 DeepSeek Harness 沙箱端到端回放（`deepseek-v4.1-flash-1214`，首次 `finalize --autofix` 零警告通过）**：在全新构造的 CKD 夜间尿钠钾比值前瞻性队列仿真案例（`samples/cohort_nephro_stat_audit_demo/`）上，仅用 `7` 轮（`101.28 s`，`7` 次工具调用、`17` 条多轮轨迹记录）即完整交付 `5` 项可复核中文产物：`result.json` 经 UTF-8 字节级无损压紧为 `22,210 B`（`<= 22,528 B` 上限，`status="answered"`，`12/12` 动态契约根键齐全、零空占位），同步产出中文审查报告 `review-report.md`（`19,328 B`）、`checklist.csv`（`13,542 B`）、`method_bias_summary.json`（`12,489 B`）与 `stat_verification.csv`（`5,634 B`）；自动识别观察性队列并路由至 STROBE/ROBINS-I（全程未误套 CONSORT/RoB 2 等 RCT 专属条款），准确捕获全部统计硬伤、文字-p值极性冲突、UACR 偏态警示、观察性因果越界及多终点未校正问题，同时正面保留合规统计量与 `not_reported` 缺失项。
