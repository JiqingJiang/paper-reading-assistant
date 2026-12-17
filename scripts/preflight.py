"""Cross-platform preflight environment check for PaperLens (docs/development-and-deployment.md)."""

from __future__ import annotations

import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_cmd(name: str, install_hint: str) -> bool:
    path = shutil.which(name)
    if not path:
        print(f"[失败] 未检测到 `{name}`。修复建议：{install_hint}")
        return False
    try:
        out = subprocess.check_output([name, "--version"], text=True, stderr=subprocess.STDOUT).strip()
        print(f"[通过] {name}: {out.splitlines()[0]}")
    except Exception:
        print(f"[通过] {name}: {path}")
    return True


def _check_port(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            print(f"[警告] 端口 {port} 当前已被占用，请确认没有重复启动的服务。")
        else:
            print(f"[通过] 端口 {port} 可用")


def main() -> int:
    print("=== PaperLens 运行环境预检 ===")
    ok = True
    ok &= _check_cmd("uv", "macOS/Linux: curl -LsSf https://astral.sh/uv/install.sh | sh ; Windows: winget install astral-sh.uv")
    ok &= _check_cmd("node", "请前往 https://nodejs.org 安装 Node.js 20+")
    ok &= _check_cmd("npm", "随 Node.js 20+ 一起安装")

    usage = shutil.disk_usage(ROOT)
    free_gb = usage.free / (1024**3)
    if free_gb < 2.0:
        print(f"[警告] 当前磁盘剩余空间仅 {free_gb:.1f} GB（若需下载本地 MinerU 模型建议预留 ≥ 10 GB）。")
    else:
        print(f"[通过] 磁盘剩余空间：{free_gb:.1f} GB")

    _check_port(8000)
    _check_port(5173)

    env_file = ROOT / ".env"
    example_file = ROOT / ".env.example"
    if not env_file.exists() and example_file.exists():
        shutil.copy2(example_file, env_file)
        print("[提示] 已自动从 .env.example 生成 .env。如需接入 DeepSeek/通义千问，请在 .env 中填写 LLM_API_KEY（不填也可在离线演示模式运行）。")
    elif env_file.exists():
        print("[通过] 已检测到 .env 配置文件")

    if not ok:
        print("\n环境预检未通过，请按上方中文指引修复后重试。", file=sys.stderr)
        return 1
    print("\n环境预检全部通过！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
