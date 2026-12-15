$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RootDir

python scripts\preflight.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ">>> [1/4] 同步后端依赖..."
Push-Location backend
uv sync
Write-Host ">>> [2/4] 执行数据库迁移..."
uv run alembic upgrade head
Pop-Location

Write-Host ">>> [3/4] 检查前端依赖..."
if (-not (Test-Path "frontend\node_modules")) {
  Push-Location frontend
  npm install
  Pop-Location
}

function Stop-PortListener([int]$Port) {
  Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
}

Write-Host ">>> [4/4] 启动后端 (http://localhost:8000) 与前端 (http://localhost:5173)..."
$api = Start-Process -PassThru -NoNewWindow -WorkingDirectory "$RootDir\backend" -FilePath "uv" -ArgumentList "run","uvicorn","app.main:app","--host","127.0.0.1","--port","8000","--reload","--reload-dir","app"
try {
  Push-Location frontend
  npm run dev
} finally {
  Pop-Location
  Write-Host "正在停止服务并清理端口 (8000 / 5173)..."
  if ($api -and -not $api.HasExited) {
    taskkill /PID $api.Id /T /F 2>$null | Out-Null
  }
  Stop-PortListener 8000
  Stop-PortListener 5173
  Write-Host "服务已停止，端口已释放。"
}
