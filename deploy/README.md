# PaperLens 单机生产部署指南（Docker Compose）

## 1. 推荐配置
- 4 核 CPU / 16 GB 内存 / 100 GB SSD（支持 ≤ 200 注册用户、20 并发 SSE 问答）。
- 有 NVIDIA GPU 时可附加 `docker-compose.gpu.yml` 加速 MinerU 解析。

## 2. 首次启动
```bash
cp .env.example .env
# 编辑 .env，至少修改 SECRET_KEY、POSTGRES_PASSWORD 与 LLM_API_KEY
docker compose -f deploy/docker-compose.yml up -d --build
```
访问 `http://<server-ip>`，首个注册的账号自动成为管理员。

## 3. HTTPS 配置（Let's Encrypt）
建议在宿主机或前置 Caddy / Nginx 终止 TLS 1.3 并反向代理至 `127.0.0.1:80`（务必保留 `proxy_buffering off` 以支持 SSE 流式推送）。

## 4. 备份与恢复
- **备份**：运行 `bash scripts/backup.sh`，将生成 PostgreSQL SQL dump、Qdrant 快照与 `app_data.tar.gz`。
- **恢复**：
  ```bash
  docker compose -f deploy/docker-compose.yml exec -T postgres \
    psql -U paperlens paperlens < backups/<ts>/postgres.sql
  ```

## 5. 升级流程
```bash
git pull
docker compose -f deploy/docker-compose.yml up -d --build
# api 容器启动时会自动执行 `alembic upgrade head`
```
