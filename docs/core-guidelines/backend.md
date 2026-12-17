# 后端研发规范（`CG-B*`）

- **`CG-B1` 运行时模型全链路透传**：请求期从数据库解析的用户配置模型 `active_llm` 必须透传至 `RetrievalPipeline`、`AgentRunner`、`AcademicToolKit` 与 `CitationVerifier`；当 `.env` 配置了独立 `LLM_JUDGE_API_KEY` 时，核验器使用独立的 `LLMClient(settings)`，避免非 OpenAI `provider_type` 错配。
- **`CG-B2` 重排来源显式化与在线/离线分层拒答**：`RerankClient.rerank_with_source()` 必须显式区分 `"api" | "none" | "lexical_fallback"` 并写入 Trace；多语言查询并行独立打分取逐元素最大值，不混拼中英文。在线有 LLM 时仅对 0 证据或真实 API 极端低分（`< 0.05`）短路，灰区交由 LLM 输出 `<<NO_ANSWER>>`；离线无 LLM 评测保留 `refusal_threshold` 硬门禁。
- **`CG-B3` SSE 事件契约顺序不可破坏**：`ChatService.stream_answer()` 严格保持 `evidence < token < citations < verification < done` 顺序；为实现流式秒点跳页，在 `evidence` 事件中随附初步 `citations`，不得在 `token` 前提前发送独立 `citations` 事件。
- **`CG-B4` 引用解析与核验聚合双端对齐**：`postprocess.py` 支持多编号组 `[1, 2]`、`[1，2]`、`[1、2]` 与越界单号剔除；`verifier.py` 的 `verify_sentences()` 与 `aggregate_citation_verdicts()` 共享 `_build_block_citations()`，同块继承句必须照常执行真实核验并在聚合阶段保留最严优先级（`unsupported > partial > supported`）。
- **`CG-B5` 并发缓存安全**：模块级共享缓存（`_QUERY_EMBED_CACHE`、`_RERANK_CACHE`）必须使用 `threading.Lock` 保护读写；配置了 API Key 但因瞬时故障退化为 `lexical_fallback` 的结果禁止写入缓存。
