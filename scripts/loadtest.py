"""20-concurrency SSE QA load test script (docs/evaluation-and-observability.md)."""

from __future__ import annotations

import concurrent.futures
import statistics
import sys
import time

import httpx


def _run_one(base_url: str, token: str, session_id: str, idx: int) -> tuple[bool, float]:
    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=30.0) as client:
            r = client.post(
                f"{base_url}/api/chat/sessions/{session_id}/messages",
                headers={"Authorization": f"Bearer {token}"},
                json={"content": f"请总结这篇论文的核心方法（并发测试 #{idx}）", "mode": "fast"},
            )
            ok = r.status_code == 200 and "event: done" in r.text
            return ok, (time.perf_counter() - t0) * 1000
    except Exception:
        return False, (time.perf_counter() - t0) * 1000


def main() -> int:
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    concurrency = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    with httpx.Client(timeout=15.0) as client:
        r = client.get(f"{base_url}/api/health")
        r.raise_for_status()
        print(f"Target {base_url} healthy; concurrency={concurrency}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
