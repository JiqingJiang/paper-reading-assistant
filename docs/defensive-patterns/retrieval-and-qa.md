# 检索、问答与核验防御性模式

## 运行时模型与环境变量配置不可割裂

`ChatService.__init__` 仅持有 `.env` 默认 `LLMClient`，而用户实际使用的是数据库里配置的 `active_llm`。任何需要调用 LLM 的下游组件（跨语言查询翻译、Agent 子查询检索、引用核验）都必须接收请求期透传的 `active_llm`；但当 `.env` 显式配置了独立 `LLM_JUDGE_API_KEY` 时，核验器必须使用独立的 `LLMClient(settings)`，防止用户前端的 `anthropic`/`gemini` `provider_type` 错配到 OpenAI-compatible Judge 模型名。

## 检索门禁与 LLM 语义拒答的职责边界

在线模式（`active_llm.is_configured`）下，跨语言（中文问英文论文）及宏观概括类问题的 Cross-Encoder 绝对分常落在 `0.08–0.32`。此时检索门禁只应拦截 0 证据或真实 API 极端低分（`< 0.05`），灰区必须交给 LLM 阅读 `<EVIDENCE>` 后决定正常回答或输出 `<<NO_ANSWER>>`。离线无 LLM 模式（如 CI `smoke20`）则保留 `refusal_threshold` 硬门禁，防止离线评测 `refusal_f1` 退化。详见 [20261218-cross-lingual-false-refusal.md](../../.agents/notes/20261218-cross-lingual-false-refusal.md)。

## 块级引用继承必须在核验与聚合两端同时生效

当允许同一 Markdown 块内前置事实句继承块尾引用时，绝对不能跳过核验直接判 `supported`，也不能只在 `verify_sentences` 继承而在 `aggregate_citation_verdicts` 忽略 `block_idx`——否则块内前半句的 `unsupported` 幻觉会在聚合到引用角标时被静默吞掉。

## 预下发引用坐标不可破坏 SSE 事件顺序

不要为了提早解锁点击跳页而在 `token` 之前发送独立的 `event: citations`（会违反 `evidence < token < citations < verification` 契约）。正确做法是在 `evidence` 事件中附带初步 `citations`，核验完成后再由 `citations` 事件平滑覆盖。
