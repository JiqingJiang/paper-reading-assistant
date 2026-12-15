# 12 · Agentic 研究引擎（Agentic RAG & Research Agent）

> 状态：v0.3 · 已同步多片段意图路由增强、参考文献专向子查询拆解及在 `arxiv_bench30` 上的实测验证。
> 核心原则：**不造 Agent 框架轮子**——直接基于 **LangGraph** 编排状态图；亮点落在**自适应路由（简单题直走 RAG，复杂题进 Agent 循环）、学术专用工具集、证据充分性自反思（Self-Reflection）、人机协同（Human-in-the-Loop）以及 Agent 轨迹可评测**。

---

## 1. 为什么需要 Agentic，以及何时触发

普通单轮 RAG 的局限：
1. **多跳推理失败**：问题涉及论文 A 的方法、论文 B 的数据集和表 3 的数值比较，一次检索无法同时召回全部证据。
2. **上下文碎片化**：检索只命中某一段，但理解公式或实验设置需要通读整个小节（`3.2 Training Details`）。
3. **跨模态与计算盲区**：需要查看某张曲线图的趋势，或者基于表格数据计算提升百分比。
4. **参考文献盲区**：论文正文提到"沿用 Smith et al. (2022) 的设置"，用户想知道那篇外部文献到底做了什么。

### 自适应路由（Adaptive Router）
为了兼顾**延迟、成本与能力**，不是所有问题都跑多步 Agent：

| 模式 | 触发条件 | 路径 | 典型延迟 |
|---|---|---|---|
| **Fast RAG** | 单篇简单事实问句、元数据问句、或用户手动选择"快速模式" | 直接走 `04` 单轮检索 → `05` 生成与核验 | 2–5 s |
| **Agentic Research** | 路由器判定为多跳、跨章节综合、跨篇深度对比、表格计算、图文结合、参考文献核验（触发词含 `结合/综合/参考文献/消融/分别/ablation/reference` 等），或用户手动开启"深度研究模式" | 进入 LangGraph 状态图（最多 `max_steps` 轮工具调用）→ 汇总证据 → `05` 生成与核验 | 8–25 s |

路由由轻量规则 + 结构化 LLM 分类器完成，分类结果写入 `qa_traces.route`。在 `Planner` 阶段拆解子问题时，保留完整原问 + 核心子句查询，并在涉及文献引证时自动追加 `References <拉丁术语>` 专向子查询（上限 4 路），在 `arxiv_bench30` 上将 `multi_fragment` Recall@8 由 44.45% 提升至 88.89%。

---

## 2. LangGraph 状态图设计（`backend/app/agent/`）

```mermaid
flowchart TB
  START([用户输入 + 历史 + 范围]) --> ROUTE{Adaptive Router}
  ROUTE -->|fast_rag| FAST[单轮检索 04]
  FAST --> SYNTH[带引用综合生成 05]

  ROUTE -->|agentic| PLAN[Planner: 拆解子问题与初始工具计划]
  PLAN --> ACT[Tool Executor: 并发/顺序调用学术工具]
  ACT --> REFLECT{Reflector: 证据是否充分?<br/>且 steps < max_steps?}
  REFLECT -->|不足: 改写/换工具/补查章节| ACT
  REFLECT -->|充分 或 触达预算上限| SYNTH

  SYNTH --> VERIFY[引用核验 05 §2]
  VERIFY --> END([SSE 输出 + 完整轨迹落库])
```

### 核心状态对象（`AgentState`，纯 Pydantic 映射）
```python
class AgentStep(BaseModel):
    step_no: int
    thought: str                      # 本步意图（面向用户展示的简明中文，≤80 字）
    tool_name: str
    tool_args: dict[str, Any]
    observation_summary: str          # 工具返回摘要（≤200 字）
    new_chunk_ids: list[str]
    latency_ms: int
    status: Literal["ok", "empty", "error"]

class AgentState(BaseModel):
    question: str
    scope_paper_ids: list[str]
    sub_questions: list[str]
    steps: list[AgentStep]
    collected_evidences: list[RetrievedChunk]  # 去重后的证据池
    missing_aspects: list[str]                 # Reflector 认为仍缺的证据点
    step_count: int = 0
    max_steps: int = 6
    token_budget_remaining: int = 16000
    termination_reason: Literal["sufficient", "max_steps", "token_budget", "timeout", "error"] | None = None
```

> 架构边界：LangGraph 仅允许存在于 `backend/app/agent/` 内部；对 `services/` 暴露统一接口 `AgentRunner.run_stream(...) -> AsyncIterator[StreamEvent]`，不泄漏 LangGraph 内部类型。

---

## 3. 学术专用工具集（6 个只读受控工具）

所有工具均为**无副作用或受控只读**（杜绝提示词注入导致的数据破坏），底层直接复用已有 `retrieval/`、`parsing/`、`workflows/` 能力：

| # | 工具名 | 参数 | 能力与返回值 | 优先级 |
|---|---|---|---|---|
| T1 | `search_papers` | `query, paper_ids?, section_hint?, kind?`（text/table/figure/abstract） | 调用 04 混合检索+重排，支持按章节/块类型过滤，返回 top-5 `RetrievedChunk` | P0 |
| T2 | `read_section` | `paper_id, section_path` | 读取指定章节的完整有序块（截断上限 2500 token），解决 chunk 碎片化 | P0 |
| T3 | `table_query` | `action(list/get/lookup/rank/diff), ...` | 复用 05 §5 表格数值工具，精确查表、排序、做差 | P0 |
| T4 | `python_calc` | `expression` | **受限 AST 数学计算器**（仅允许四则运算、`math`/`statistics` 白名单函数，禁止 `import`/IO/循环），用于计算相对提升、均值、标准差 | P0 |
| T5 | `inspect_figure` | `paper_id, block_id, question` | 将 `Block.image_path` 截图送入 VLM 回答特定视觉问题（如"图 4 中蓝线在 x=100 后的趋势"）；未配置 `VLM_MODEL` 时优雅退化返回图注+机器描述 | P1 |
| T6 | `lookup_external_ref` | `query_or_doi` | 查询 Crossref / arXiv / Semantic Scholar 公开只读 API，核验论文中引用的外部文献是否存在、获取标题/作者/年份/摘要；明确标注"外部来源（未在当前文献库）"，不混入本地论文引用编号 | P1 |

---

## 4. 自反思与纠错检索（Self-Reflection / Corrective RAG）

每轮工具执行后，`Reflector` 节点评估：
1. 每个 `sub_question` 是否已有可溯源证据覆盖？
2. 若检索结果为空或相关性低（重排最高分 < τ），决定下一步纠错动作：
   - 换用英文/中文专业术语重新 `search_papers`；
   - 改用 `read_section` 读整个方法/实验章节；
   - 改用 `table_query` 查实验结果表。
3. 若连续 2 步未新增有效证据（`new_chunk_ids` 为空），提前终止循环，避免空转。
4. 即使触达 `max_steps` 或 `token_budget`，也必须**优雅降级**进入 `Synthesize`（已有部分证据则诚实说明已查到什么、缺什么；全无证据则走 `05 §4` 拒答路径），严禁报错崩溃或死循环。

---

## 5. Human-in-the-Loop（人机协同中断点，P1）

对于**综述草稿生成（FR-21）**与**深度调研导出**这类多步高耗时工作流，使用 LangGraph `checkpoint`（持久化到现有 SQLite/PostgreSQL）实现两个人工确认点：
1. **提纲/研究计划确认**：Agent 读完课题内论文速读卡后生成研究计划与提纲 → 暂停（`waiting_user`）→ 用户增删小节或调整论文范围 → 恢复执行逐节检索与撰写。
2. **外部推荐文献导入确认**：当 `lookup_external_ref` 发现关键缺失前置论文且有开放获取 PDF 时，向用户展示候选清单 → 用户勾选后才触发 `POST /papers/import` 下载入库，**Agent 不得未经确认自动下载外部文件**。

---

## 6. 预算、安全与防失控护栏

| 护栏项 | 默认值（可配置） | 超限行为 |
|---|---|---|
| 最大步数 `AGENT_MAX_STEPS` | 6 | 停止调用工具，基于已有证据作答并注明"已达研究步数上限" |
| 单次问答总 Token 预算 `AGENT_TOKEN_BUDGET` | 16,000 | 同上 |
| 单次 Agent 总超时 `AGENT_TIMEOUT_S` | 45 s | 同上 |
| 工具并发上限 | 3 | 防止瞬时打爆外部 API |
| 参数校验 | Pydantic 严格校验 | 参数非法时把错误信息作为 Observation 返回给模型自我修正（最多重试 1 次） |
| 租户隔离 | 所有本地工具由运行器强制注入 `user_id` 与允许的 `paper_ids` | 模型无法通过篡改参数读取他人论文 |

---

## 7. 前端展示与 SSE 扩展事件

在 `05 §6` SSE 契约基础上新增 2 个事件（Fast RAG 模式不发送，前端自动兼容）：
- `agent_plan`：`{"mode": "agentic", "sub_questions": [...]}`
- `agent_step`：`{"step_no", "thought", "tool_name", "tool_args", "observation_summary", "status", "latency_ms"}`

前端呈现（遵循 `08-frontend-ux.md` 反 AI 味原则）：
- 回答正上方提供一个**默认折叠的细边框时间线条目**（如 `已查阅 3 处正文、1 张表格，耗时 6.4s ▾`），展开后可看每一步查了什么、耗时多少，点击步骤中的论文/表格可直接跳转 PDF；
- 提问框左下角提供简洁切换：`自动 / 快速 / 深度研究`。

---

## 8. 验收标准

1. **单测**：
   - `python_calc` 安全性测试：合法数学表达式通过，任何 `__import__`、`open`、属性访问、`eval` 均被 AST 拦截；
   - 护栏测试（Mock LLM 故意循环调用工具）：在 `max_steps=6` 或连续 2 步空结果时准确终止并优雅降级；
   - 租户隔离测试：Mock LLM 传入非法的 `paper_id`，工具层拒绝并返回越权提示。
2. **集成测试**：
   - 简单问题命中 `fast_rag` 路由（0 次 Agent 循环）；
   - 多跳+表格计算问题命中 `agentic` 路由，依次调用 `search_papers` / `table_query` / `python_calc`，最终回答带有效引用且 `qa_traces` 完整保存 `steps`。
3. **评测验收（对应 `09-evaluation.md §4.9`）**：
   - 消融实验 `E-A1`（单轮 RAG vs Agentic RAG）在 `multihop_qa60` 上，Agentic 模式正确性显著高于单轮 RAG（配对检验 p < 0.05）；
   - 工具选择准确率 ≥ 85%，死循环率为 0%。
