"""Academic bibliography formatters: GB/T 7714-2015 and APA 7 (specs/06 §3.1)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@dataclass
class CitationMeta:
    authors: list[str]
    title: str
    year: int | None = None
    venue: str | None = None
    venue_type: str = "journal"  # journal | conference | preprint
    doi: str | None = None
    volume_issue_pages: str | None = None


def _is_chinese_author(name: str) -> bool:
    return bool(_CJK_RE.search(name))


def _format_apa_author(name: str) -> str:
    s = name.strip()
    if _is_chinese_author(s):
        return s
    parts = s.split()
    if len(parts) == 1:
        return parts[0]
    surname = parts[-1]
    initials = " ".join(f"{p[0].upper()}." for p in parts[:-1] if p)
    return f"{surname}, {initials}"


def _format_gbt_author(name: str) -> str:
    s = name.strip()
    if _is_chinese_author(s):
        return s
    parts = s.split()
    if len(parts) == 1:
        return parts[0].upper()
    surname = parts[-1].upper()
    initials = " ".join(p[0].upper() for p in parts[:-1] if p)
    return f"{surname} {initials}"


def format_gbt7714(meta: CitationMeta, index: int = 1) -> str:
    """Format a reference entry strictly per GB/T 7714-2015 sequential numeric style."""
    authors = [a.strip() for a in meta.authors if a.strip()]
    is_zh = any(_is_chinese_author(a) for a in authors) or bool(_CJK_RE.search(meta.title))

    if not authors:
        author_str = "佚名" if is_zh else "Anonymous"
    elif len(authors) <= 3:
        author_str = ", ".join(_format_gbt_author(a) for a in authors)
    else:
        et_al = "等" if is_zh else "et al"
        author_str = ", ".join(_format_gbt_author(a) for a in authors[:3]) + f", {et_al}"

    type_code = {"journal": "[J]", "conference": "[C]", "preprint": "[EB/OL]"}.get(
        meta.venue_type, "[J]"
    )
    venue = (meta.venue or ("arXiv preprint" if not is_zh else "预印本")).strip()
    year = str(meta.year) if meta.year else "n.d."

    tail = f"{venue}, {year}"
    if meta.volume_issue_pages:
        tail += f": {meta.volume_issue_pages}"
    if meta.doi:
        tail += f". DOI: {meta.doi}"

    return f"[{index}] {author_str}. {meta.title.strip()}{type_code}. {tail}."


def format_apa7(meta: CitationMeta) -> str:
    """Format a reference entry strictly per APA 7th edition."""
    authors = [a.strip() for a in meta.authors if a.strip()]
    formatted = [_format_apa_author(a) for a in authors]

    if not formatted:
        author_str = "Anonymous."
    elif len(formatted) == 1:
        author_str = f"{formatted[0]}" + ("" if formatted[0].endswith(".") else ".")
    elif len(formatted) == 2:
        author_str = f"{formatted[0]}, & {formatted[1]}" + (
            "" if formatted[1].endswith(".") else "."
        )
    elif len(formatted) <= 20:
        author_str = ", ".join(formatted[:-1]) + f", & {formatted[-1]}"
        if not author_str.endswith("."):
            author_str += "."
    else:
        author_str = ", ".join(formatted[:19]) + f", ... {formatted[-1]}"
        if not author_str.endswith("."):
            author_str += "."

    year_str = f"({meta.year})." if meta.year else "(n.d.)."
    venue = (meta.venue or "arXiv").strip()
    doi_str = f" https://doi.org/{meta.doi}" if meta.doi else ""
    return f"{author_str} {year_str} {meta.title.strip()}. {venue}.{doi_str}".strip()


def format_inline_apa7(meta: CitationMeta) -> str:
    authors = [a.strip() for a in meta.authors if a.strip()]
    year_str = str(meta.year) if meta.year else "n.d."
    if not authors:
        return f"({meta.title[:16]}, {year_str})"
    if len(authors) == 1:
        a = authors[0] if _is_chinese_author(authors[0]) else authors[0].split()[-1]
        return f"({a}, {year_str})"
    if len(authors) == 2:
        a1 = authors[0] if _is_chinese_author(authors[0]) else authors[0].split()[-1]
        a2 = authors[1] if _is_chinese_author(authors[1]) else authors[1].split()[-1]
        return f"({a1} & {a2}, {year_str})"
    first = authors[0] if _is_chinese_author(authors[0]) else authors[0].split()[-1]
    suffix = "等" if _is_chinese_author(authors[0]) else " et al."
    return f"({first}{suffix}, {year_str})"


def format_bibliography(
    items: list[CitationMeta],
    style: str = "gbt7714",
) -> list[str]:
    if style == "apa":
        formatted = [format_apa7(m) for m in items]
        return sorted(formatted, key=lambda s: s.lower())
    return [format_gbt7714(m, index=i) for i, m in enumerate(items, start=1)]
