#!/usr/bin/env python3
"""Mechanical gate for PaperLens SDD living specs, AGENTS.md routing, flat notes, and explicit skills."""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

NOTE_FILENAME_RE = re.compile(r"^\d{8}-[a-z0-9][a-z0-9-]*\.md$")
MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
REQUIRED_SECTIONS = ("## 问题", "## 决策", "## 备选方案", "## 影响")
ROOT_AGENTS_MAX_LINES = 100


def verify_all(repo_root: Path = REPO_ROOT) -> list[str]:
    errors: list[str] = []
    notes_root = repo_root / ".agents" / "notes"
    skills_root = repo_root / ".agents" / "skills"

    # 1. Root AGENTS.md exists and stays concise
    root_agents = repo_root / "AGENTS.md"
    if not root_agents.exists():
        errors.append("Missing root AGENTS.md")
    else:
        non_empty = [
            ln for ln in root_agents.read_text(encoding="utf-8").splitlines() if ln.strip()
        ]
        if len(non_empty) > ROOT_AGENTS_MAX_LINES:
            errors.append(
                f"Root AGENTS.md exceeds budget: {len(non_empty)} non-empty lines > {ROOT_AGENTS_MAX_LINES}"
            )

    # 2. Subdirectory AGENTS.md routing files & Claude symlinks
    for sub_agents in (
        "backend/AGENTS.md",
        "frontend/AGENTS.md",
        "docs/AGENTS.md",
        "scripts/AGENTS.md",
    ):
        if not (repo_root / sub_agents).exists():
            errors.append(f"Missing routing file: {sub_agents}")

    claude_md = repo_root / "CLAUDE.md"
    if not claude_md.exists():
        errors.append("Missing root CLAUDE.md (should symlink to AGENTS.md)")
    claude_skills = repo_root / ".claude" / "skills"
    if not claude_skills.exists():
        errors.append("Missing .claude/skills (should symlink to ../.agents/skills)")

    # 3. Validate flat .agents/notes/ tree (active notes at root + archived/ subfolder)
    if not notes_root.is_dir():
        errors.append("Missing .agents/notes/ directory")
    else:
        if (notes_root / "INDEX.md").exists():
            errors.append(
                "Forbidden .agents/notes/INDEX.md (flat directory filenames serve as index)"
            )

        for child in sorted(notes_root.iterdir()):
            if child.name.startswith("."):
                continue
            if child.is_dir():
                if child.name != "archived":
                    errors.append(
                        f"Unexpected subdirectory in .agents/notes/: {child.name} "
                        "(keep .agents/notes/ flat; only 'archived/' is allowed)"
                    )
                    continue
                for arch_item in sorted(child.iterdir()):
                    if arch_item.name.startswith("."):
                        continue
                    if not arch_item.is_file():
                        errors.append(
                            f"Unexpected directory in .agents/notes/archived/: {arch_item.name}"
                        )
                        continue
                    if arch_item.name == "AGENTS.md":
                        continue
                    if not NOTE_FILENAME_RE.match(arch_item.name):
                        errors.append(
                            f"Invalid archived note filename: {arch_item.relative_to(repo_root)} "
                            "(expected YYYYMMDD-kebab-slug.md)"
                        )
                        continue
                    arch_text = arch_item.read_text(encoding="utf-8")
                    if "Status: archived" not in arch_text:
                        errors.append(
                            f"{arch_item.relative_to(repo_root)} missing 'Status: archived'"
                        )
                continue

            if child.name in {"AGENTS.md", "README.md"}:
                continue
            if not NOTE_FILENAME_RE.match(child.name):
                errors.append(
                    f"Invalid note filename: {child.relative_to(repo_root)} "
                    "(expected YYYYMMDD-kebab-slug.md)"
                )
                continue
            text = child.read_text(encoding="utf-8")
            if "Status: active" not in text and "Status: draft" not in text:
                errors.append(
                    f"{child.relative_to(repo_root)} missing 'Status: active' (or 'Status: draft')"
                )
            for sec in REQUIRED_SECTIONS:
                if sec not in text:
                    errors.append(
                        f"{child.relative_to(repo_root)} missing required section '{sec}'"
                    )

    # 4. Validate .agents/skills/ (all must be slash-command-only to prevent auto-triggering)
    if not skills_root.is_dir():
        errors.append("Missing .agents/skills/ directory")
    else:
        for skill_dir in sorted(skills_root.iterdir()):
            if skill_dir.name.startswith(".") or not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                errors.append(
                    f"Skill directory missing SKILL.md: {skill_dir.relative_to(repo_root)}"
                )
                continue
            text = skill_md.read_text(encoding="utf-8")
            head = text[:600]
            if not text.startswith("---") or "name:" not in head or "description:" not in head:
                errors.append(
                    f"Skill missing YAML frontmatter name/description: {skill_md.relative_to(repo_root)}"
                )
            if "disable-model-invocation: true" not in head:
                errors.append(
                    f"Project skill must be slash-command-only (`disable-model-invocation: true`): "
                    f"{skill_md.relative_to(repo_root)}"
                )

    # 5. Validate local relative Markdown links across AGENTS.md, active docs/, active notes/, and skills/
    md_files: list[Path] = []
    for rel in (
        "README.md",
        "CONTRIBUTING.md",
        "AGENTS.md",
        "backend/AGENTS.md",
        "backend/app/prompts/README.md",
        "frontend/AGENTS.md",
        "scripts/AGENTS.md",
        "evals/README.md",
        "evals/ANNOTATION_GUIDE.md",
        "deploy/README.md",
    ):
        p = repo_root / rel
        if p.exists():
            md_files.append(p)

    docs_root = repo_root / "docs"
    if docs_root.is_dir():
        for p in sorted(docs_root.rglob("*.md")):
            if "archive" in p.relative_to(docs_root).parts:
                continue
            md_files.append(p)

    if notes_root.is_dir():
        for p in sorted(notes_root.iterdir()):
            if p.is_file() and p.suffix == ".md":
                md_files.append(p)
        archived_agents = notes_root / "archived" / "AGENTS.md"
        if archived_agents.exists():
            md_files.append(archived_agents)

    if skills_root.is_dir():
        md_files.extend(sorted(skills_root.rglob("*.md")))

    for md_file in md_files:
        text = md_file.read_text(encoding="utf-8")
        stripped = re.sub(r"```[\s\S]*?```", "", text)
        stripped = re.sub(r"`[^`\n]+`", "", stripped)
        for match in MD_LINK_RE.finditer(stripped):
            raw_target = match.group(1).strip()
            if (
                not raw_target
                or raw_target.startswith(("http://", "https://", "mailto:", "#"))
                or "<" in raw_target
            ):
                continue
            target_path = raw_target.split("#", 1)[0]
            if not target_path:
                continue
            resolved = (md_file.parent / target_path).resolve()
            if not resolved.exists():
                errors.append(
                    f"Broken relative link in {md_file.relative_to(repo_root)}: {raw_target}"
                )

    return errors


def main() -> int:
    errors = verify_all()
    if errors:
        print("Agent context verification FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("verify_agent_context: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
