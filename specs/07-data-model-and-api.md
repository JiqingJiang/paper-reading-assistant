# 07 · 数据模型与接口契约（Data Model & API）

> 状态：v0.1 · 主键统一用 UUIDv7 字符串（时间有序，SQLite/PostgreSQL 通用）。时间统一 UTC 存储、前端按本地时区显示。所有表含 `created_at`、`updated_at`。

## 1. 数据表

```mermaid
erDiagram
  users ||--o{ papers : owns
  users ||--o{ collections : owns
  collections }o--o{ papers : "collection_papers"
  papers ||--o{ chunks : has
  papers ||--o{ references_ : has
  papers ||--o| paper_cards : has
  users ||--o{ chat_sessions : owns
  chat_sessions ||--o{ chat_messages : has
  chat_messages ||--o| qa_traces : has
  chat_messages ||--o{ feedback : has
  users ||--o{ comparison_tables : owns
  users ||--o{ review_drafts : owns
  users ||--o{ notes : owns
  jobs }o--|| papers : "target(optional)"
  eval_runs ||--o{ eval_items : has
```

| 表 | 关键字段 | 说明 |
|---|---|---|
| `users` | id, email(unique), password_hash(argon2id), display_name, role(`user`/`admin`), is_active, daily_quota_override | |
| `invite_codes` | code, created_by, used_by, expires_at | REGISTRATION_MODE=invite |
| `papers` | id, user_id, file_sha256, filename, size_bytes, page_count, status(`queued`/`parsing`/`indexing`/`ready`/`failed`), status_detail, progress(0–100), parser, parser_version, parse_tier, quality_score, title, title_alt, authors(JSON), year, venue, doi, arxiv_id, abstract, keywords(JSON), lang, short_name, tags(JSON), index_version, error_message | `UNIQUE(user_id, file_sha256)` |
| `collections` | id, user_id, name, description | |
| `collection_papers` | collection_id, paper_id | 复合主键 |
| `chunks` | id, paper_id, seq, kind, section_path(JSON), text, embed_text, token_count, lang, page_start, page_end, spans(JSON), block_ids(JSON), index_version | 向量在 Qdrant |
| `embedding_cache` | key(sha256), model, vector(BLOB/bytea) | |
| `references_` | id, paper_id, seq, raw_text, parsed(JSON：authors/title/year/venue/doi) | 表名避开 SQL 关键字 |
| `paper_cards` | paper_id, content(JSON，含引用), status, prompt_version | 速读卡 |
| `chat_sessions` | id, user_id, title, scope_type(`paper`/`collection`/`custom`/`library`), scope_ids(JSON), settings(JSON：mode[`auto`/`fast`/`agentic`], strict, allow_general_knowledge) | |
| `chat_messages` | id, session_id, role(`user`/`assistant`), content, agent_steps(JSON), sentences(JSON), citations(JSON), verdicts(JSON), status(`complete`/`interrupted`/`refused`/`error`), usage(JSON) | |
| `qa_traces` | id, message_id, payload(JSON，见 05 §7), prompt_version, model, latency_ms | 大字段 |
| `feedback` | id, message_id, user_id, rating(`up`/`down`/`citation_error`), comment, added_to_eval(bool) | |
| `comparison_tables` | id, user_id, title, paper_ids(JSON), dimensions(JSON), cells(JSON), summary, status | |
| `review_drafts` | id, user_id, collection_id, topic, outline(JSON), sections(JSON), citation_style, status | |
| `notes` | id, user_id, paper_id(nullable), collection_id(nullable), source_type, source_ref(JSON), content_md, tags(JSON) | |
| `jobs` | id, type(`parse`/`index`/`card`/`reindex_all`/`eval_run`/`compare`/`review_section`), payload(JSON), status(`pending`/`running`/`done`/`failed`/`cancelled`), priority, attempts, max_attempts(3), locked_by, locked_at, heartbeat_at, run_after, error | 见 ADR-0005 |
| `usage_daily` | user_id, date, parse_pages, qa_count, llm_tokens_in, llm_tokens_out, est_cost | |
| `model_settings` | key, value(JSON) | 后台修改的模型配置，覆盖 `.env` |
| `eval_runs` | id, name, dataset, config(JSON), config_hash, git_commit, status, metrics(JSON), report_path, started_at, finished_at | |
| `eval_items` | id, run_id, item_id, input(JSON), output(JSON), scores(JSON), judge_reason | |

## 2. 任务队列语义（`jobs`）

- worker 每 1 秒轮询；领取任务时用原子更新（PostgreSQL：`SELECT ... FOR UPDATE SKIP LOCKED`；SQLite：`UPDATE ... WHERE id=? AND status='pending'` 并检查影响行数）。
- 运行中每 15 秒写 `heartbeat_at`；超过 2 分钟无心跳的 `running` 任务视为僵死，重置为 `pending`（`attempts+1`）。
- 失败按指数退避重试（30s、2min、10min），达到 `max_attempts` 后置 `failed`。
- 任务处理必须**幂等**：重复执行同一个 parse/index 任务结果一致（先清理旧产物再写）。
- 进度通过更新 `papers.progress/status_detail` 暴露，前端轮询或 SSE 订阅。

## 3. REST API

前缀 `/api`；认证 `Authorization: Bearer <JWT>`（access 2 小时 + refresh 14 天，refresh 存 httpOnly cookie）。错误统一格式：`{"error": {"code": "PAPER_NOT_FOUND", "message": "人话描述", "details": {}}}`。列表接口统一 `?page=&page_size=`（默认 20，最大 100），返回 `{"items": [], "total": n}`。

| 模块 | 方法与路径 | 说明 | FR |
|---|---|---|---|
| 认证 | `POST /auth/register` · `POST /auth/login` · `POST /auth/refresh` · `POST /auth/logout` · `GET /auth/me` | | 01 |
| 论文 | `POST /papers`（multipart，多文件）· `POST /papers/import`（`{arxiv_id}` 或 `{doi}`） | 返回已创建/已存在列表 | 03 |
| | `GET /papers`（筛选：collection_id, tag, status, q, year；排序） · `GET /papers/{id}` · `PATCH /papers/{id}`（元数据、标签） · `DELETE /papers/{id}` | | 02, 05 |
| | `POST /papers/{id}/reparse`（`{tier}`） · `GET /papers/{id}/status` | | 04, 07 |
| | `GET /papers/{id}/file`（原 PDF，鉴权后流式返回） · `GET /papers/{id}/parsed`（ParsedDocument，支持 `?pages=`） · `GET /papers/{id}/quality` | | 06, 07 |
| | `GET /papers/{id}/card` · `POST /papers/{id}/card/regenerate` | | 23 |
| 课题 | `GET/POST /collections` · `PATCH/DELETE /collections/{id}` · `POST /collections/{id}/papers`（批量加入） · `DELETE /collections/{id}/papers/{paper_id}` | | 02 |
| 问答 | `GET/POST /chat/sessions` · `PATCH/DELETE /chat/sessions/{id}` · `GET /chat/sessions/{id}/messages` | | 16 |
| | `POST /chat/sessions/{id}/messages`（**SSE**，事件见 05 §6） · `POST /chat/messages/{id}/stop` | | 10–15 |
| | `POST /chat/quick`（选中即问：`{paper_id, text, action}`，SSE） | | 17 |
| | `POST /chat/messages/{id}/feedback` | | 33 |
| 工作流 | `POST /compare`（创建并开始，SSE 推送 `cell`/`summary`/`done`） · `GET /compare/{id}` · `PATCH /compare/{id}/cells`（手动编辑） · `POST /compare/{id}/cells/regenerate` · `GET /compare/{id}/export?format=md\|csv\|xlsx` | | 20 |
| | `POST /reviews` · `POST /reviews/{id}/outline` · `PUT /reviews/{id}/outline` · `POST /reviews/{id}/draft`（SSE） · `GET /reviews/{id}` · `GET /reviews/{id}/export?format=docx\|md&style=gbt7714\|apa` | | 21 |
| 笔记 | `GET/POST /notes` · `PATCH/DELETE /notes/{id}` · `GET /notes/export` | | 22 |
| 评测 | `GET /evals/datasets` · `POST /evals/runs` · `GET /evals/runs` · `GET /evals/runs/{id}` · `GET /evals/runs/{id}/items` · `GET /evals/compare?run_ids=` | 管理员 | 30 |
| 管理 | `GET /admin/users` · `PATCH /admin/users/{id}` · `GET/POST /admin/invites` · `GET/PUT /admin/model-settings` · `POST /admin/model-settings/test` · `GET /admin/usage` · `GET /admin/traces/{message_id}` · `POST /admin/reindex` | 管理员 | 31, 32 |
| 系统 | `GET /health`（DB、Qdrant、模型服务连通性） · `GET /version` | 无需认证（health 仅返回 ok/fail） | |

## 4. 权限规则

- 用户只能访问自己的论文、课题、会话、笔记、对比表、综述（服务层统一校验 `owner_id == current_user.id`，越权返回 404 而不是 403，避免泄露资源存在性）。
- 管理员能管理用户与配置，**默认不能查看其他用户的论文内容与问答**；trace 查看仅显示元数据和检索 chunk_id，正文需用户在反馈中授权（`feedback.added_to_eval=true`）后才可见。
- 文件下载接口必须鉴权，禁止静态目录直接暴露 `DATA_DIR`。

## 5. 验收标准

1. Alembic 迁移在 SQLite 与 PostgreSQL 上都能从空库升级到最新版本（CI 中两种都跑）。
2. 每个接口至少 1 个成功用例 + 1 个鉴权/越权失败用例的 API 测试。
3. 后端导出 OpenAPI 文档，前端类型由 `openapi-typescript` 生成，CI 校验二者一致。
4. 任务队列：并发 3 个 worker 抢 10 个任务，每个任务恰好执行 1 次；杀掉运行中的 worker，任务在心跳超时后被重新领取。
