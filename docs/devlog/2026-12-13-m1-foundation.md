# 2026-12-13 · M1：工程骨架、账号与文献库

## 1. 目标与范围
完成 `specs/11-milestones-and-acceptance.md` 定义的 **M1**（FR-01, FR-02, FR-03 P0, FR-04 骨架, FR-31 env）：前后端分层目录、机械架构门禁、全量数据库迁移（SQLite + PostgreSQL 兼容）、JWT/Argon2id 认证与邀请码、PDF 校验与去重上传、DB 轻量任务队列、前端登录/文献库/课题页以及 CI 流水线。

## 2. 实际完成项
- **后端 `backend/`**：
  - 严格按 `specs/02-architecture.md §4` 建立 `domain / db / api / services / parsing / indexing / retrieval / agent / answering / workflows / evals / adapters / workers / prompts`。
  - `tests/test_architecture_rules.py` 机械检查全部 5 条依赖方向铁律。
  - Alembic 初始迁移 `0001_initial_schema.py` 建齐 `specs/07 §1` 全部 21 张表（UUIDv7 主键 + UTC 时间戳 + SQLite WAL/FK）。
  - 认证系统：Argon2id 哈希、首用户自动管理员、登录失败 5 次锁定 15 分钟、JWT access(2h) + httpOnly cookie refresh(14d) + `token_version` 登出作废、邀请码模式。
  - 文献与课题：PyMuPDF 校验 `%PDF-` / 加密拦截 / 页数与体积上限、同用户 SHA-256 去重、UUID 存储路径、跨用户越权统一返回 404。
  - DB 任务队列：`JobQueue`（SQLite 原子 UPDATE + PostgreSQL `FOR UPDATE SKIP LOCKED`）、心跳、2 分钟僵死回收、指数退避重试，支持 `APP_EMBEDDED_WORKER=true` 单进程内嵌线程模式。
- **前端 `frontend/`**：
  - 落实 `specs/08-frontend-ux.md` 色彩令牌（`--paper #F6F7F4`、`--accent #24584A`）、自托管 `@fontsource` 字体、56px 悬停展开侧栏、表格式文献库（非卡片墙）、单行收起态拖拽上传区、行内解析进度条与课题页。
  - 导出 `backend/openapi.json` 并通过 `openapi-typescript` 生成 `frontend/src/api/schema.d.ts`。
- **CI**：`.github/workflows/ci.yml` 覆盖 ruff、mypy、SQLite & PostgreSQL 迁移测试、OpenAPI 契约一致性、前端 lint/typecheck/vitest/build。

## 3. 遇到的真实坑与解决办法
1. **本机默认 Python 3.14 生态兼容性**：锁定 `backend/.python-version` 为 `3.12`，通过 `uv` 托管 CPython 3.12.7。
2. **PyMuPDF 2.2 弃用 `import fitz`**：统一切换为 `import pymupdf`，消除 `FutureWarning`。
3. **Alembic `fileConfig` 缺少 `qualname`**：在 `alembic.ini` 补齐 `logger_sqlalchemy` / `logger_alembic` 的 `qualname` 字段。

## 4. 实测验证结果
- `uv run ruff check .` & `uv run ruff format --check .`：全部通过（0 errors）。
- `uv run mypy app/domain app/services`：`Success: no issues found in 10 source files`。
- `uv run pytest -v`：`12 passed, 1 skipped (PG env), 0 failed`。
- `npm run lint && npm run typecheck && npm run test && npm run build`：0 errors，首屏 JS `76.05 kB gzip`（≤ 300 kB 要求）。
