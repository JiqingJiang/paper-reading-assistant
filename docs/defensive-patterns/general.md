# 通用防御性模式

## 共享内存缓存必须加锁且隔离瞬时故障

模块级 `OrderedDict` LRU 缓存（如 `pipeline.py` 中的 `_QUERY_EMBED_CACHE`、`_RERANK_CACHE`）在 FastAPI 并发请求或 `ThreadPoolExecutor` 多查询并行执行时会被多线程同时读写。任何 `get + move_to_end` 或 `popitem` 必须在同一把 `threading.Lock` 内完成，否则会出现 `KeyError`。此外，当配置了上游 API Key 但本次请求因瞬时超时降级到 `lexical_fallback` 时，必须跳过缓存写入，防止降级分数污染后续正常请求。

## 静默降级必须显式暴露来源

凡是存在“在线 API → 本地规则兜底”的适配器（如 `RerankClient`、`EmbeddingClient`），不得只返回裸分数值而不带来源标识。调用方必须能区分 `"api"` 与 `"lexical_fallback"`，避免拿只针对真实模型的绝对阈值去裁决离线词面打分。

## 代理与本地环境依赖显式声明

开发机常开启 Clash 等 SOCKS 代理，底层 HTTP 客户端依赖必须显式声明 `httpx[socks]`（安装 `socksio`），避免重建 `.venv` 后出现 `Using SOCKS proxy, but the 'socksio' package is not installed`。
