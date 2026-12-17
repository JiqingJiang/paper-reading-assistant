#!/usr/bin/env sh
set -eu

mkdir -p "${DATA_DIR:-/mnt/workspace/data}"

if [ -z "${SECRET_KEY:-}" ] || [ "${SECRET_KEY}" = "change-me-to-a-random-32-byte-string" ]; then
  SECRET_KEY="$(/app/backend/.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))')"
  export SECRET_KEY
fi

/app/backend/.venv/bin/alembic upgrade head
exec /app/backend/.venv/bin/uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-7860}" \
  --workers 1
