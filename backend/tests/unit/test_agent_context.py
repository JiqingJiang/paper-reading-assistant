"""Ensure PaperLens SDD living specs, AGENTS.md routing, flat notes, skills, and links stay valid."""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "verify_agent_context.py"


def test_agent_context_structure_and_links() -> None:
    spec = importlib.util.spec_from_file_location("verify_agent_context", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    errors = mod.verify_all(REPO_ROOT)
    assert not errors, "Agent context verification failed:\n" + "\n".join(errors)
