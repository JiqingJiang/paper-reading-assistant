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

kill_tree() {
  local pid=$1
  local sig=${2:-TERM}
  if [ -z "$pid" ]; then
    return 0
  fi
  local children
  children=$(pgrep -P "$pid" 2>/dev/null || true)
  for child in $children; do
    kill_tree "$child" "$sig"
  done
  kill "-$sig" "$pid" 2>/dev/null || true
}

free_port() {
  local port=$1
  local pids
  pids=$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)
  if [ -n "$pids" ]; then
    echo "$pids" | xargs kill -TERM 2>/dev/null || true
    sleep 0.5
    pids=$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)
    if [ -n "$pids" ]; then
      echo "$pids" | xargs kill -KILL 2>/dev/null || true
    fi
  fi
}

CLEANED_UP=0
cleanup() {
  if [ "$CLEANED_UP" -eq 1 ]; then
    return 0
  fi
  CLEANED_UP=1
  echo ""
  echo "正在停止服务并清理端口 (8000 / 5173)..."
  kill_tree "${API_PID:-}" TERM
  kill_tree "${FE_PID:-}" TERM
  sleep 0.5
  kill_tree "${API_PID:-}" KILL
  kill_tree "${FE_PID:-}" KILL
  free_port 8000
  free_port 5173
  echo "服务已停止，端口已释放。"
}

trap cleanup INT TERM HUP EXIT

(cd backend && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app) &
API_PID=$!

(cd frontend && npm run dev) &
FE_PID=$!

echo ""
echo "=============================================="
echo " PaperLens 已启动！"
echo " 前端访问地址: http://localhost:5173"
echo " 后端接口文档: http://localhost:8000/docs"
echo " 按 Ctrl+C 停止所有服务并自动释放端口"
echo "=============================================="
wait
