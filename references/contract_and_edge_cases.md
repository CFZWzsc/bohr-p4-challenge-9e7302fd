# 动态输出契约适配、22 KB 预算守护与异常降级手册

## 1. 四种动态 `output_contract` 全兼容规则

`/input/case.json -> output_contract` 是 `/app/output/result.json` 的唯一权威契约定义，工具链自动兼容以下四种形态：
1. 键值类型字典（`{"case_id": "string", "findings": "array", ...}`）
2. JSON Schema 对象（`{"properties": {...}, "required": [...]}`）
3. `fields` 包装对象（`{"fields": [...]}` 或 `{"fields": {...}}`）
4. 字段名或字段描述列表（`["summary", ...]` 或 `[{"name": "summary", "type": "string"}]`）

**绑定铁律**：
- 100% 保留契约声明的原始根键名，严禁改名、合并或删除；`case_id` 原样复制。
- 若契约包含 `{"type": "path", "value": "..."}` 伴生文件声明，必须在 `/app/output/` 真实写出对应相对路径文件（如 `methodological-review-report.md`、`facet-findings-ledger.csv` 等）；未指定报告文件名时默认写 `/app/output/review-report.md`。
- **诚实空数组原则**：对于完全合规或无冲突的稿件，若某缺陷/冲突/错误数组键确实为零条目，应保留诚实空数组 `[]`，严禁为了“非空”而编造虚假缺陷。仅禁止保留 `TODO` / `TBD` / `pending` 等未替换占位词。

## 2. 诚实 `status` 状态机

- **稿件完整可读时**：默认填写 `"status": "answered"`；若运行时 `output_contract` 对 `status` 显式声明了枚举集合（如 `complete` / `success`），则严格对齐至该契约枚举。`finalize --autofix` 绝不将正常完成的案例错误降级为 `"partial"`。
- **受限或异常输入时**：
  - `partial`：仅提供残缺章节、部分图表/扫描页无法提取、或预算逼近上限而提前收口（须在 `uncertainty` 写清受限范围）；
  - `insufficient_input`：缺少 `/input` 目录、空 `case.json` `{}` 或无可提取稿件文本；
  - `failed`：`case.json` JSON 损坏或不可恢复解析异常（仍须写出合法可解析的 `result.json` 并 `exit 0`）；
  - `blocked`：环境或权限阻塞。

## 3. `result.json <= 22,528 B`（22 KB）预算分配策略

为防止长输出触发 16,384 tokens 单轮截断并保证评测端稳定读取：
- **长文归报告、结构归 JSON**：详尽方法学阐述、完整对照表与作者回复指引全部写入 Markdown 审稿报告（建议 `8–16 KB`）；`/app/output/result.json` 目标控制在 `10–18 KB`，硬上限 `22,528 B`。
- JSON 中单条 `verbatim_quote` 控制在 `<= 135` 字符，不把整篇 Markdown 报告全文嵌入 JSON 字段。
- 写出一次 `result.json` 后**不要手工反复重写压字节**，直接执行 `tools/audit_workbench.py finalize --autofix`：若超过 `22,528 B`，工具按 7 级渐进策略无损压紧（紧凑序列化 → 次要长说明精简 → 引文适度截短 → 嵌套冗余注记裁剪），严格保留 100% 契约根键、定位锚点、严重度、归类与复算数字。

## 4. 异常与边缘场景处置表

| 异常情形 | 确定性处置方式 |
|---|---|
| 缺 `/input` 目录或 `case.json` | 写入 `status="insufficient_input"`、`case_id="unknown"` 的合法 `result.json`，记录于 `missing_information`，`exit 0` |
| `case.json` JSON 损坏 | 继续扫描同目录其余文件，写入 `status="failed"` 与解析异常类型，`exit 0` |
| 空 `case.json`（`{}`）且无正文文件 | 写入 `status="insufficient_input"`，`case_id="unspecified"`，`exit 0` |
| 纯扫描无文本层 PDF 或缺 PDF 解析后端 | 在读取记录与 `uncertainty` 明确标注 `scan_no_text` / `no_backend`，受影响检查面标 `not_checked`，绝不猜测图内数字，`status="partial"` |
| 仅有摘要或缺失方法/结果章节 | 仅审已提供文本，缺节检查面标 `not_checked` 并说明原因，`status="partial"` |
| 缺少 `p` 值、自由度或样本量 | 标 `not_reported` 与 `AUTHOR_INPUT_NEEDED`，绝不反推或编造 |
| 混合语言导致局部语义歧义 | 审查清晰可读部分，歧义段落带锚点记入 `unverifiable` 与 `human_confirm` |
| 轮次或时长逼近 Harbor 预算上限 | 立即收口，确保 `result.json`（全契约键且 `<= 22,528 B`）与主报告已落盘，如实标 `partial` 并记录未完成范围 |
| 意外运行异常 | 捕获异常并安全写出 `status="failed"` 兜底 `result.json`，始终返回 `exit 0` |
