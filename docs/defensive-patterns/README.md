# 防御性工程模式（Defensive Patterns）

在修改检索、Agent、核验、缓存、SSE 流式接口或前端阅读器组件前，按改动面先读对应页面，防止复发已定位过的架构级暗坑：

| 改动面 | 必读文档 |
|---|---|
| 缓存并发、降级兜底、离线/在线分流、代理环境 | [general.md](general.md) |
| 跨语言检索、Rerank、拒答门禁、引用核验、SSE 顺序 | [retrieval-and-qa.md](retrieval-and-qa.md) |
| 流式正文一致性、Markdown 引用正则、视觉噪音治理 | [frontend-ui.md](frontend-ui.md) |
