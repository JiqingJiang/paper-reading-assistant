"""Local filesystem storage adapter with UUID-based safe paths."""

from __future__ import annotations

import shutil
from pathlib import Path


class LocalFileStorage:
    """Stores PDFs and artifacts under DATA_DIR using UUID keys (no user filename in path)."""

    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if self.root not in candidate.parents and candidate != self.root:
            raise ValueError(f"Unsafe storage key: {key}")
        return candidate

    def save_pdf(self, paper_id: str, content: bytes) -> str:
        key = str(Path("papers") / paper_id / "original.pdf")
        dest = self._safe_path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return key

    def get_path(self, key: str) -> Path:
        return self._safe_path(key)

    def save_json_artifact(self, paper_id: str, filename: str, raw_json: str) -> str:
        key = str(Path("papers") / paper_id / filename)
        dest = self._safe_path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(raw_json, encoding="utf-8")
        return key

    def read_text(self, key: str) -> str:
        return self._safe_path(key).read_text(encoding="utf-8")

    def exists(self, key: str) -> bool:
        return self._safe_path(key).exists()

    def delete_paper_dir(self, paper_id: str) -> None:
        target = self._safe_path(str(Path("papers") / paper_id))
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
