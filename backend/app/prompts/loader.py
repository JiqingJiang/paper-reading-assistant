"""Versioned prompt loader (AGENTS.md §3.3)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=64)
def load_prompt(name: str, version: str = "v1") -> tuple[str, str]:
    """Return `(prompt_text, prompt_version_tag)` from `app/prompts/<name>.<version>.md`."""
    path = PROMPTS_DIR / f"{name}.{version}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    text = path.read_text(encoding="utf-8").strip()
    return text, f"{name}.{version}"
