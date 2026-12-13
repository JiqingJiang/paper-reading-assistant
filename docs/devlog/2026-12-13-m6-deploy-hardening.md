# 2026-12-13 · M6：跨平台一键启动、Docker 部署与生产硬化

## 1. 目标与范围
完成 `specs/11-milestones-and-acceptance.md` 定义的 **M6**（`10-nfr-deployment-security.md`）：跨平台一键启动脚本与环境预检、Docker Compose 生产部署与 GPU 覆盖配置、备份恢复脚本、20 并发压测脚本、安全硬化自动化测试以及最终文档同步。

## 2. 实际完成项
- **跨平台一键启动**：`scripts/preflight.py`、`scripts/start.sh`（macOS/Linux）、`scripts/start.ps1` & `scripts/start.bat`（Windows 10/11）、`scripts/backup.sh`、`scripts/loadtest.py`。
- **Docker Compose 单机生产部署**：`deploy/docker-compose.yml`（nginx + api + worker + postgres:16 + qdrant）、`deploy/docker-compose.gpu.yml`、`deploy/nginx.conf`（SSE `proxy_buffering off`）、`Dockerfile.{api,worker,frontend}`、`deploy/README.md`。
- **安全硬化测试**：`tests/integration/test_security_hardening.py` 覆盖路径遍历文件名清洗、跨用户 404 隔离、恶意提示词注入 PDF 处理、以及管理员查看未授权用户 Trace 自动脱敏原始提问。

## 3. 实测验证结果
- `python3 scripts/preflight.py`：环境预检通过。
- `uv run pytest -v`：全部通过（含安全硬化与 5 条架构门禁）。
- `uv run python -m app.evals.run --dataset smoke20 --config evals/configs/default.yaml --gate`：`EVAL GATE PASSED.`。
- `npm run lint && npm run typecheck && npm run test && npm run build`：全部通过。
