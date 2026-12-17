# Single-container Dockerfile for ModelScope Studio / Docker PaaS (port 7860)
FROM node:20-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --registry=https://registry.npmmirror.com
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

WORKDIR /app/backend
RUN pip install --no-cache-dir -i https://mirrors.aliyun.com/pypi/simple/ --extra-index-url https://pypi.org/simple uv

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

COPY backend/ ./
COPY --from=frontend-build /app/frontend/dist /app/frontend/dist
COPY deploy/hf-entrypoint.sh /app/hf-entrypoint.sh
RUN chmod +x /app/hf-entrypoint.sh

ENV APP_ENV=prod \
    APP_EMBEDDED_WORKER=true \
    QDRANT_MODE=embedded \
    DATABASE_URL=sqlite:////mnt/workspace/data/app.db \
    DATA_DIR=/mnt/workspace/data \
    QDRANT_PATH=/mnt/workspace/data/qdrant \
    PARSER_DEFAULT=mineru_local \
    MAX_UPLOAD_SIZE_MB=15 \
    MAX_UPLOAD_PAGES=100 \
    SANDBOX_MODE=true \
    SANDBOX_RETENTION_HOURS=24 \
    SANDBOX_MAX_PAPERS_PER_USER=5 \
    REGISTRATION_MODE=open \
    FRONTEND_DIST_DIR=/app/frontend/dist \
    PORT=7860

EXPOSE 7860
ENTRYPOINT ["/app/hf-entrypoint.sh"]
