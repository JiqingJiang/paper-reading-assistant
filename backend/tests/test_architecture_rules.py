"""Architecture dependency rule enforcement (specs/02-architecture.md §2).

These mechanical checks prevent layer violations across all milestones:
1. `domain` must not import any other `app.*` package or external frameworks
   (`fastapi`, `sqlalchemy`, `llama_index`, `mineru`, `langgraph`).
2. `api/routers` may only call `services` (plus `domain`, `api.deps`, `config`);
   it must not import `parsing`, `indexing`, `retrieval`, `answering`, `adapters`,
   `db`, or `workers`.
3. `llama_index` is restricted to `indexing`, `retrieval`, `adapters`.
   `langgraph` is restricted to `agent`.
4. `mineru` / `magic_pdf` is restricted to `adapters/parsers`.
5. `workers` and `api/routers` must never import each other.
"""

from __future__ import annotations

import ast
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent / "app"


def _iter_python_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


def _extract_imports(py_file: Path) -> list[tuple[int, str]]:
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))
    imports: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append((node.lineno, node.module))
    return imports


def _rel_module(py_file: Path) -> str:
    rel = py_file.relative_to(APP_ROOT).with_suffix("")
    return ".".join(rel.parts)


def test_rule_1_domain_has_no_forbidden_imports() -> None:
    forbidden_external = {
        "fastapi",
        "sqlalchemy",
        "llama_index",
        "mineru",
        "magic_pdf",
        "langgraph",
        "qdrant_client",
    }
    violations: list[str] = []
    for py_file in _iter_python_files(APP_ROOT / "domain"):
        for lineno, mod in _extract_imports(py_file):
            top = mod.split(".")[0]
            if top in forbidden_external:
                violations.append(f"{py_file.name}:{lineno} imports forbidden '{mod}'")
            if mod.startswith("app.") and not mod.startswith("app.domain"):
                violations.append(f"{py_file.name}:{lineno} imports internal '{mod}'")
    assert not violations, "Rule 1 violations:\n" + "\n".join(violations)


def test_rule_2_routers_only_depend_on_services_and_domain() -> None:
    forbidden_internal = {
        "app.parsing",
        "app.indexing",
        "app.retrieval",
        "app.answering",
        "app.agent",
        "app.workflows",
        "app.evals",
        "app.adapters",
        "app.db",
        "app.workers",
    }
    violations: list[str] = []
    for py_file in _iter_python_files(APP_ROOT / "api" / "routers"):
        for lineno, mod in _extract_imports(py_file):
            for prefix in forbidden_internal:
                if mod == prefix or mod.startswith(prefix + "."):
                    violations.append(f"{_rel_module(py_file)}:{lineno} imports '{mod}'")
    assert not violations, "Rule 2 violations:\n" + "\n".join(violations)


def test_rule_3_llamaindex_and_langgraph_boundaries() -> None:
    llama_allowed = ("indexing", "retrieval", "adapters")
    langgraph_allowed = ("agent",)
    violations: list[str] = []
    for py_file in _iter_python_files(APP_ROOT):
        rel = _rel_module(py_file)
        first_pkg = rel.split(".")[0]
        for lineno, mod in _extract_imports(py_file):
            top = mod.split(".")[0]
            if top == "llama_index" and first_pkg not in llama_allowed:
                violations.append(f"{rel}:{lineno} leaks llama_index ('{mod}')")
            if top == "langgraph" and first_pkg not in langgraph_allowed:
                violations.append(f"{rel}:{lineno} leaks langgraph ('{mod}')")
    assert not violations, "Rule 3 violations:\n" + "\n".join(violations)


def test_rule_4_mineru_only_in_adapters_parsers() -> None:
    violations: list[str] = []
    for py_file in _iter_python_files(APP_ROOT):
        rel = _rel_module(py_file)
        for lineno, mod in _extract_imports(py_file):
            top = mod.split(".")[0]
            if top in {"mineru", "magic_pdf"} and not rel.startswith("adapters.parsers"):
                violations.append(f"{rel}:{lineno} imports '{mod}' outside adapters/parsers")
    assert not violations, "Rule 4 violations:\n" + "\n".join(violations)


def test_rule_5_workers_and_routers_mutually_isolated() -> None:
    violations: list[str] = []
    for py_file in _iter_python_files(APP_ROOT / "workers"):
        for lineno, mod in _extract_imports(py_file):
            if mod == "app.api" or mod.startswith("app.api."):
                violations.append(f"{_rel_module(py_file)}:{lineno} imports '{mod}'")
    for py_file in _iter_python_files(APP_ROOT / "api" / "routers"):
        for lineno, mod in _extract_imports(py_file):
            if mod == "app.workers" or mod.startswith("app.workers."):
                violations.append(f"{_rel_module(py_file)}:{lineno} imports '{mod}'")
    assert not violations, "Rule 5 violations:\n" + "\n".join(violations)
