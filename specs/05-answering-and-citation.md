# 05 · 带引用的回答生成与引用核验（Answering & Citation）

> 状态：v0.2 · 已同步多模型与思考深度按次切换、上下文窗口与会话记忆管理、精读方法论注入、引用图表预览及全链路 Trace 指标。

## 1. 回答生成

### 1.1 输入
`RetrievalResult.evidences`（已编号 `[1]..[n]`）+ 独立问句 + 由**上下文管理器**按 token 预算裁剪的近期对话与会话长期记忆摘要 + 可选**精读方法论模板（Methodology Playbook）**指令 + 单次对话模型参数（`provider_id`、`model`、`thinking_level`）+ 模式开关（`allow_general_knowledge`、`strict`）。

### 1.2 输出格式约定
- 流式 Markdown 正文；按要点或段落收敛标注引用标记 `[n]`（同源连续多句在要点/段落末尾合并标注一次，单处一般 1～2 个编号）；
- 只允许引用 `<EVIDENCE>` 中提供的纯数字证据编号，禁止将工具名写成方括号标签；工具辅助数据隔离在 `<TOOL_AUXILIARY_DATA>` 块中；
- 证据不足时，模型**只输出**特殊标记 `<<NO_ANSWER>>` 与一句话原因（触发拒答 UI）；
- `allow_general_knowledge=true` 时，不来自证据的句子必须以 `〔通用知识〕` 开头且不带 `[n]`。

### 1.3 系统提示词要点（`prompts/answer_system.v2.md`，以文件维护，带版本号）
1. 只依据证据作答；按要点或段落末尾合并标注核心事实/数值/图表来源 `[n]`，不每小句重复贴标；不得编造数字、作者、论文。
2. 回答语言跟随提问语言；专业术语首次出现时附原文，如"注意力机制（attention）"。
3. **观点归属**：证据若来自"相关工作/引言"中对他人工作的转述，必须写成"该论文提到，Smith 等人发现……[3]"，不得把被转述的结论当成本论文的结论。
4. 表格数值必须原样引用，不得估算；需要计算时调用表格工具（§5）。
5. 先给结论，再给依据；跨篇问题按论文分点或用小表格。
6. 不确定时说"证据中没有说明"，不要猜测。

提示词修改必须同步提升 `prompt_version`，评测报告记录所用版本。

### 1.4 引用后处理（生成完成后立即执行）
1. **分块与句子切分**：按 Markdown 段落/列表项分配 `block_idx`，并在块内进行中英文分句（处理小数点、缩写、`et al.`、引用标记位置）。
2. **引用解析与清洗**：剔除非数字伪工具标签（如 `[表格工具结果]`）及**越界编号**（不存在的证据删除并计入 `invalid_citation_count`），提取每句的 `[n]` 列表。
3. **事实句识别与块内引用继承**：无引用的句子用规则判定是否为事实句；若同一 `block_idx` 内存在其他带引用的句子，核验阶段自动继承块内引用集合并照常执行真实性核验，仅当整块均无引用时记为 `uncited`。
4. 生成 `AnswerSentence { idx, text, citation_ids, is_factual, block_idx }`。

## 2. 引用核验（Citation Verification，FR-12）

### 2.1 流程
对每个带引用的句子，构造 `(句子, 被引证据全文列表)`，交给核验器：

```text
输入：句子 S；证据 E1..Ek（全文）
输出 JSON：{
  "label": "supported" | "partial" | "unsupported",
  "quotes": [{"evidence": 2, "quote": "原文中最能支持 S 的连续片段（≤40 字/词）"}],
  "reason": "≤30 字，unsupported/partial 时必填"
}
```

- 默认实现：**LLM 核验器**（`LLM_JUDGE_MODEL`，建议与生成模型不同家族，降低"自己给自己打分"的偏差），**一次调用批量核验 ≤ 10 个句子**，用 JSON Schema / 结构化输出约束；解析失败重试 1 次，仍失败则该批标记 `unverified`。
- P2 对照实现：本地 NLI 模型（多语言 cross-encoder）做蕴含判断，用于消融实验和降低成本。
- `quotes` 交给 04 §4 的定位器生成精确高亮；核验关闭时，退化为在证据中用词面相似度（字符 n-gram）找最相近的句子作为 quote。

### 2.2 呈现与策略
| label | 默认模式 | 严格模式（`strict=true`） |
|---|---|---|
| supported | 角标正常显示 | 同左 |
| partial | 角标显示黄色点，悬停看原因 | 保留，标黄 |
| unsupported | 句子浅红底 + "原文不支持"提示 | 删除该句，末尾追加"已移除 N 处无法核实的陈述" |
| uncited 事实句 | 灰色波浪下划线"无出处" | 删除 |

核验结果通过 SSE `verification` 事件**在正文流完之后**推送（不阻塞首字）；前端先显示"核验中"状态。

### 2.3 时延与成本
- 核验批量并发执行，目标：在正文结束后 ≤ 4 秒内完成（P95，≤ 12 句）。
- 每次问答记录核验 token 用量，计入用户用量统计。

## 3. 引用对象（`domain/citation.py`）

```python
class Citation(BaseModel):
    id: int                       # 回答内编号 n
    chunk_id: str
    paper_id: str
    paper_short: str              # 如 "Vaswani2017" / "张三2023"
    section_path: list[str]
    page_start: int
    snippet: str                  # 悬停预览（≤ 300 字）
    highlights: list[Span]        # 精确高亮区域
    match_level: Literal["exact", "fuzzy", "block"]
    kind: str | None = None       # text / table / figure / abstract
    image_url: str | None = None  # 命中图表块时返回切片图访问地址，供回答区直接预览

class SentenceVerdict(BaseModel):
    sentence_idx: int
    label: Literal["supported", "partial", "unsupported", "uncited", "unverified", "not_required"]
    quotes: list[dict]
    reason: str | None
```

论文短名生成规则：英文 `第一作者姓 + 年份`，中文 `第一作者全名 + 年份`；无作者时用标题前 3 个词；同名冲突追加 a/b。

## 4. 拒答（FR-13）

触发条件（满足任一）：
1. 检索阶段最高重排分 < τ（04 §3.5）；
2. 模型输出 `<<NO_ANSWER>>`；
3. 严格模式下核验后剩余句子为 0。

呈现：明确说明"在所选的 N 篇论文中未找到与该问题直接相关的内容"，并列出最接近的 3 个段落（可点击跳转），提供按钮"扩大到整个文献库"/"允许结合通用知识重新回答"。

## 5. 表格数值工具（FR-15，P1）

**不让模型执行任意代码**；改为提供受限的函数调用工具（LLM function calling），基于 `Block.table_cells`：

| 工具 | 说明 |
|---|---|
| `list_tables(paper_ids)` | 返回表格 id、表注、表头 |
| `get_table(table_id)` | 返回二维网格（JSON） |
| `lookup(table_id, row_contains, col_contains)` | 模糊匹配行列，返回单元格及其行列名 |
| `rank(table_id, col_contains, order, top_k)` | 某列排序（自动解析数值，忽略 `±`、`%`、加粗标记） |
| `diff(table_id, cell_a, cell_b)` | 两个数值单元格的差与相对变化 |

工具结果作为证据进入上下文，引用定位到该表格块。最多 4 轮工具调用，超出则基于已有结果回答。

## 6. SSE 事件契约（`POST /api/chat/sessions/{id}/messages`）

| event | data | 说明 |
|---|---|---|
| `status` | `{"stage": "routing" \| "planning" \| "rewriting" \| "retrieving" \| "generating" \| "verifying"}` | 阶段提示 |
| `agent_plan` | `{"mode": "agentic", "sub_questions": [...]}` | 仅 Agentic 模式触发（见 12 §7） |
| `agent_step` | `{"step_no", "thought", "tool_name", "tool_args", "observation_summary", "status", "latency_ms"}` | 仅 Agentic 模式，每步工具调用推送 |
| `evidence` | `{"evidences": [{id, paper_short, page, section, snippet, image_url?}]}` | 检索/研究完成后推送，前端可提前展示"参考来源"与图表预览 |
| `thinking` | `{"text": "..."}` | 开启思考深度且模型返回推理过程时推送 |
| `token` | `{"text": "..."}` | 正文增量 |
| `citations` | `{"citations": Citation[]}` | 正文结束后 |
| `verification` | `{"sentences": AnswerSentence[], "verdicts": SentenceVerdict[]}` | 核验完成 |
| `refusal` | `{"reason": "...", "nearest": [...]}` | 拒答 |
| `error` | `{"code": "...", "message": "人话错误信息"}` | |
| `done` | `{"message_id", "trace_id", "usage": {...}, "timings_ms": {...}}` | |

客户端断开时服务端应停止生成并保存已生成部分（标记 `interrupted`）。

## 7. 问答链路追踪（Trace）

每条助手消息存一条 `qa_traces` 记录，完整记录：
- **细粒度瀑布耗时**：`rewrite_ms`、`query_ms`、`embed_ms`、`search_ms`、`rerank_ms`、`agent_ms`、`ttft_ms`、`llm_ms`、`verify_ms`、`total_ms`；
- **检索与生成明细**：原问题、改写查询、路由、Agent 决策步骤、命中证据的四路得分（Dense / BM25 / RRF / Rerank）、精读方法论名称、`thinking_text`、Prompt 与 Answer 预览、核验摘要及 token 用量。
- **坏例回流**：支持在评测与监控台按消息钻取完整 Trace，并一键将低分或异常样本沉淀至 `evals/datasets/badcases/items.jsonl`。

## 8. 验收标准

1. 单测：分句（中英文 10+ 用例）、引用解析（越界编号删除）、事实句判定、论文短名生成、严格模式删除逻辑、拒答触发三条件。
2. 集成测试（用固定的假 LLM 响应）：SSE 事件顺序正确；越界引用被删除；`unsupported` 句子在严格模式下被移除。
3. 端到端（真实模型，fixtures 论文）：5 个预设问题全部得到带引用的回答，点击引用能定位（`match_level` 中 `exact+fuzzy` ≥ 80%）；2 个预设的不可回答问题触发拒答。
4. 评测：达到 09 §4 的生成与引用阈值。
