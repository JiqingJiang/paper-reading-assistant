# Agent Note: 英文论文中文提问误拒答的跨语言检索与拒答门禁改造

Status: implemented
Date: 2026-12-18
Issue: [#1](https://github.com/JiqingJiang/paper-reading-assistant/issues/1)

## 问题

在英文论文下使用中文提出常规研读问题时，系统经常在证据已经由向量检索召回的前提下直接触发拒答，而开启「允许结合通用知识重新回答」绕过检索门禁后，模型立刻可以纯基于原文给出完整回答。问题不是单一阈值过高，而是四个环节叠加造成的系统性错配：其一，`ChatService.__init__` 用环境变量构造 `self.llm` 并注入 `RetrievalPipeline` 与 `CitationVerifier`，请求期从数据库解析的用户模型 `active_llm` 未向下透传，导致仅在界面配置 API Key 时中译英查询扩展静默跳过，退化为仅含 30 个词条的静态词典；其二，`RerankClient` 在未配置 `RERANK_API_KEY` 或上游调用失败时静默降级为中英文词面交集打分，而拒答门禁只判断 `rerank_provider != "none"`，跨语言词面零交集将分数压至 `0.0–0.17`；其三，即使真实调用 `BAAI/bge-reranker-v2-m3`，`RetrievalPipeline` 将中英文查询用空格拼接为单串喂给 Cross-Encoder，且跨语言概括类提问的 Sigmoid 绝对分天然常落在 `0.08–0.32`；其四，检索阶段用静态绝对阈值 `0.35` 直接短路，架空了后续 LLM 阅读 `<EVIDENCE>` 后自行输出 `<<NO_ANSWER>>` 的语义拒答防线。

## 决策

全链路统一运行时模型配置。`ChatService.stream_answer` 解析出 `active_llm` 后，将其显式透传至 `RetrievalPipeline.retrieve`、`AgentRunner.run`（经 `AcademicToolKit` 进入检索）以及 `CitationVerifier`（当未配置独立 `LLM_JUDGE_API_KEY` 时复用 `active_llm`；配置了独立 Judge Key 时保持独立的 `LLMClient(self.settings)`，避免非 OpenAI `provider_type` 错配）。同时恢复历史清理误删的 `backend/app/prompts/verify_citations.v1.md`，并在 `verifier.py` 中对模板缺失增加降级保护。

重排阶段改为多查询独立打分并显式标注分数来源。`RerankClient.rerank_with_source` 返回 `(scores, source)`，区分 `"api" | "none" | "lexical_fallback"`，并沿 `RetrievalResult` 与 `AgentRunResult` 向上透传，同时写入正常回答和拒答的 `QaTraceORM.payload`。`RetrievalPipeline` 不再把中英文查询拼成单串，而是对 `queries` 并行独立打分并按 chunk 取逐元素最大值；模块级 `_QUERY_EMBED_CACHE` 与 `_RERANK_CACHE` 增加 `threading.Lock` 防止并发竞态，且当配置了 `RERANK_API_KEY` 却因瞬时故障退化为 `lexical_fallback` 时跳过写入缓存，避免污染后续查询。

拒答门禁按「在线有 LLM」与「离线无 LLM」分层划界。在线模式下（`active_llm.is_configured`），检索门禁仅在 `evidences` 为空或真实 Rerank API 给出极端无关分数（`< min(0.05, refusal_threshold)`）时短路拒答；跨语言及概括类灰区分数（`0.05–0.35`）与 `lexical_fallback` 全部交由 LLM 阅读 `<EVIDENCE>` 后决定正常回答或输出 `<<NO_ANSWER>>`。离线无 LLM 模式（如 CI 跑 `smoke20`）保留 `max_score < refusal_threshold` 硬阈值门禁。`evals/runner.py` 同步对齐该分层逻辑。回归单测覆盖 `RerankClient` 来源识别、`active_llm` 跨语言翻译透传及 `ChatService` 四格在线/离线拒答矩阵。

## 备选方案

**直接把全局 `refusal_threshold` 从 `0.35` 调低到 `0.1` 或关闭。** 不予采用，因为离线 `smoke20` 评测没有在线 LLM 兜底，依赖该阈值在不可答问题上维持 `refusal_f1` 门禁；且不修通 `active_llm` 透传与中英文拼接，跨语言检索与排序本身仍处于降级状态。

**只对中英文查询分别 Rerank，仍保留 `0.35` 在线硬短路。** 不予采用，因为概括性、综述性问题（如“这篇论文的核心创新是什么”）与单个英文段落的 Cross-Encoder 绝对相关性分数天然偏低，即使排序正确仍会被静态绝对值误杀。

**在 `RetrievalPipeline` 缓存所有 `rerank_with_source` 返回值。** 不予采用，因为上游 Rerank API 瞬时超时触发的 `lexical_fallback` 若进入 LRU 缓存，会在淘汰前持续污染相同查询的排序结果。

**将独立 `LLM_JUDGE_API_KEY` 直接复用 `active_llm` 实例发起请求。** 不予采用，因为用户在界面选择 Anthropic/Gemini 作为 `active_llm` 时，其 `provider_type` 会错误拼接到 OpenAI-compatible Judge 模型名上，导致核验静默失败。

## 影响

在线跨语言灰区问题现在会进入 LLM 生成阶段，由模型判断证据是否充分并决定是否输出 `<<NO_ANSWER>>`，在极端无关但 Rerank 处于 `lexical_fallback` 的场景下会多一次 LLM 调用，换取零误拒答体验。跨语言提问在 `len(queries) > 1` 时会并行发起最多 2 次带缓存的 Rerank 请求，端到端延迟基本持平。离线 `smoke20` 评测 `recall_at_8` 保持 `1.0000`，`refusal_f1` 由 `0.8000` 升至 `0.8889`，`citation_precision` 由 `0.8750` 升至 `0.9375`，后端 63 项单测与架构规则全部通过。

## 改动范围

- `backend/app/domain/chunk.py`：新增 `RerankSource` 类型与 `RetrievalResult.rerank_source`。
- `backend/app/domain/agent.py`：`AgentRunResult` 复用 `RerankSource` 并新增 `rerank_source`。
- `backend/app/adapters/rerank/client.py`：新增 `rerank_with_source()` 返回打分来源，保留 `rerank()` 兼容封装。
- `backend/app/retrieval/pipeline.py`：`retrieve()` 与 `_prepare_queries()` 支持 `llm_client` 覆写；多查询并行独立 Rerank 取 `max`；为缓存加线程锁并跳过瞬时 `lexical_fallback` 缓存。
- `backend/app/agent/tools.py`、`backend/app/agent/graph.py`：向检索透传 `llm_client` 并向上汇总 `rerank_source`。
- `backend/app/services/chat_service.py`、`backend/app/evals/runner.py`：透传 `active_llm`；实施在线/离线分层拒答门禁；正常与拒答 Trace 均记录 `rerank_source`。
- `backend/app/prompts/verify_citations.v1.md`：恢复历史清理误删的引用核验提示词模板。
- `backend/pyproject.toml`：将 `httpx` 升级为 `httpx[socks]`，修复 SOCKS 代理环境下 `litellm` / `httpx` 缺少 `socksio` 导致的连接报错。
- `backend/tests/unit/test_issue_fixes.py`：新增 Rerank 来源、跨语言翻译透传及在线/离线拒答矩阵回归单测。
