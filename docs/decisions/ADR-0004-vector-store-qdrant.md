# ADR-0004 · 向量库选型：Qdrant（嵌入 + 服务双模式）

- 状态：accepted
- 日期：2026-12-13

## 背景
学生本地运行需要"零外部服务一键启动"，而服务器部署需要独立持久化服务；同时项目需要**稠密向量 + 稀疏向量（BM25）混合检索**和强租户（`user_id`）过滤。

## 备选方案
1. **Milvus**：功能强，但部署重、内存占用高，不利于学生笔记本和 4C16G 单机。
2. **Chroma**：轻量，但原生稀疏向量/混合检索和 payload 过滤性能弱于 Qdrant。
3. **pgvector**：减少一个组件，但开发态 SQLite 无法共用，且缺少原生稀疏向量支持。
4. **Qdrant**：Python SDK 原生支持本地文件嵌入模式（`path="./data/qdrant"`，无需 Docker），部署态只需改配置连 Qdrant 容器；原生支持 named dense + sparse vectors 与高效 payload 索引过滤。

## 决策
选择方案 4（Qdrant）。

## 后果
- 优势：开发态与部署态使用完全一致的检索代码；混合检索与 `user_id` 过滤原生支持。
- 代价：Qdrant 嵌入模式对本地目录加文件锁，不支持两个独立进程同时打开。为此我们在开发态（`QDRANT_MODE=embedded`）默认启用 `APP_EMBEDDED_WORKER=true`，在 `api` 进程内以受控后台线程运行 worker 并共享同一 `QdrantClient` 实例；部署态（`QDRANT_MODE=server`）则关闭该开关，恢复 `api` 与 `worker` 双进程隔离（见 `specs/02-architecture.md §3`）。
