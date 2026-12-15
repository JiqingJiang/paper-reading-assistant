#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

python3 scripts/preflight.py

echo ">>> [1/4] 同步后端 Python 依赖 (uv sync)..."
(cd backend && uv sync)

echo ">>> [2/4] 执行数据库迁移 (alembic upgrade head)..."
(cd backend && uv run alembic upgrade head)

echo ">>> [3/4] 检查前端依赖..."
if [ ! -d "frontend/node_modules" ]; then
  (cd frontend && npm install)
fi

echo ">>> [4/4] 启动 PaperLens 后端 (8000) 与前端 (5173)..."
(cd backend && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app) &
API_PID=$!

(cd frontend && npm run dev) &
FE_PID=$!

trap 'echo "正在停止服务..."; kill "$API_PID" "$FE_PID" 2>/dev/null || true' INT TERM EXIT

echo ""
echo "=============================================="
echo " PaperLens 已启动！"
echo " 前端访问地址: http://localhost:5173"
echo " 后端接口文档: http://localhost:8000/docs"
echo " 按 Ctrl+C 停止所有服务"
echo "=============================================="
wait
