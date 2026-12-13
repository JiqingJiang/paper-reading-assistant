"""Export utilities for Comparison Tables (MD/CSV/XLSX) and Review Drafts (DOCX/MD)."""

from __future__ import annotations

import csv
import io
from typing import Any

from docx import Document as DocxDocument
from openpyxl import Workbook

REVIEW_COMPLIANCE_NOTICE = (
    "合规提示：本文档是基于你的文献库自动生成的综述草稿，"
    "请逐句核对引用出处并用自己的学术语言改写，再用于任何提交的作业或论文。"
)


def export_compare_markdown(
    title: str,
    paper_labels: list[tuple[str, str]],
    dimensions: list[str],
    cells: dict[str, Any],
    summary: str = "",
) -> str:
    lines = [f"# {title}", ""]
    header = "| 论文 | " + " | ".join(dimensions) + " |"
    sep = "| --- | " + " | ".join(["---"] * len(dimensions)) + " |"
    lines.extend([header, sep])
    for pid, label in paper_labels:
        row_vals = []
        for dim in dimensions:
            cell = cells.get(f"{pid}::{dim}") or {}
            val = str(cell.get("value", "未提及")).replace("\n", " ").replace("|", "\\|")
            row_vals.append(val)
        lines.append(f"| {label} | " + " | ".join(row_vals) + " |")
    if summary:
        lines.extend(["", "## 综合对比小结", "", summary])
    return "\n".join(lines) + "\n"


def export_compare_csv(
    paper_labels: list[tuple[str, str]],
    dimensions: list[str],
    cells: dict[str, Any],
) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["论文", *dimensions])
    for pid, label in paper_labels:
        row = [label]
        for dim in dimensions:
            cell = cells.get(f"{pid}::{dim}") or {}
            row.append(str(cell.get("value", "未提及")))
        writer.writerow(row)
    return buf.getvalue().encode("utf-8-sig")


def export_compare_xlsx(
    title: str,
    paper_labels: list[tuple[str, str]],
    dimensions: list[str],
    cells: dict[str, Any],
) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = title[:28] or "对比表"
    ws.append(["论文", *dimensions])
    for pid, label in paper_labels:
        row = [label]
        for dim in dimensions:
            cell = cells.get(f"{pid}::{dim}") or {}
            row.append(str(cell.get("value", "未提及")))
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_review_markdown(
    topic: str,
    sections: list[dict[str, Any]],
    bibliography: list[str],
    *,
    include_notice: bool = True,
) -> str:
    lines = [f"# {topic}", ""]
    if include_notice:
        lines.extend([f"> {REVIEW_COMPLIANCE_NOTICE}", ""])
    for sec in sections:
        lines.append(f"## {sec.get('title', '小节')}")
        lines.append("")
        lines.append(str(sec.get("content", "")))
        lines.append("")
    if bibliography:
        lines.extend(["## 参考文献", ""])
        lines.extend(bibliography)
        lines.append("")
    return "\n".join(lines)


def export_review_docx(
    topic: str,
    sections: list[dict[str, Any]],
    bibliography: list[str],
    *,
    include_notice: bool = True,
) -> bytes:
    doc = DocxDocument()
    doc.add_heading(topic, level=0)
    if include_notice:
        p = doc.add_paragraph(REVIEW_COMPLIANCE_NOTICE)
        if p.runs:
            p.runs[0].italic = True
    for sec in sections:
        doc.add_heading(str(sec.get("title", "小节")), level=1)
        doc.add_paragraph(str(sec.get("content", "")))
    if bibliography:
        doc.add_heading("参考文献", level=1)
        for ref in bibliography:
            doc.add_paragraph(ref)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
