"""Unit tests for safe_python_calc AST sandbox and GB/T 7714 & APA 7 citation formatters."""

from __future__ import annotations

import pytest

from app.agent.tools import safe_python_calc
from app.workflows.citation_style.formatter import (
    CitationMeta,
    format_apa7,
    format_bibliography,
    format_gbt7714,
    format_inline_apa7,
)


def test_python_calc_allows_safe_math_and_blocks_injection() -> None:
    assert safe_python_calc("(0.89 - 0.62) / 0.62 * 100") == pytest.approx(43.548387, rel=1e-4)
    assert safe_python_calc("mean([10, 20, 30])") == 20.0
    assert safe_python_calc("round(sqrt(16) + abs(-3), 2)") == 7.0

    # Security: block imports, builtins, attribute access, eval, and huge exponents
    for malicious in [
        "__import__('os').system('echo pwn')",
        "open('/etc/passwd').read()",
        "eval('1+1')",
        "(1).__class__.__bases__",
        "2 ** 10000",
        "[x for x in range(10)]",
    ]:
        with pytest.raises(ValueError):
            safe_python_calc(malicious)


def test_gbt7714_and_apa7_citation_formatters_12_plus_cases() -> None:
    # 1. English 1 author journal (GB/T)
    m1 = CitationMeta(
        authors=["Ashish Vaswani"],
        title="Attention Is All You Need",
        year=2017,
        venue="NeurIPS",
        venue_type="conference",
    )
    assert format_gbt7714(m1, 1) == "[1] VASWANI A. Attention Is All You Need[C]. NeurIPS, 2017."
    # 2. English 1 author (APA)
    assert format_apa7(m1) == "Vaswani, A. (2017). Attention Is All You Need. NeurIPS."
    assert format_inline_apa7(m1) == "(Vaswani, 2017)"

    # 3. English 2 authors
    m2 = CitationMeta(
        authors=["Jacob Devlin", "Ming-Wei Chang"],
        title="BERT",
        year=2019,
        venue="NAACL",
        venue_type="conference",
    )
    assert "DEVLIN J, CHANG M." in format_gbt7714(m2, 2)
    assert format_apa7(m2) == "Devlin, J., & Chang, M. (2019). BERT. NAACL."
    assert format_inline_apa7(m2) == "(Devlin & Chang, 2019)"

    # 4. English 4 authors -> et al (GB/T) & inline et al. (APA)
    m3 = CitationMeta(
        authors=["Alice Smith", "Bob Jones", "Carol Lee", "David Wu"],
        title="Hybrid Retrieval",
        year=2025,
        venue="ACL",
        venue_type="conference",
        doi="10.1234/acl.2025",
    )
    gbt3 = format_gbt7714(m3, 3)
    assert "SMITH A, JONES B, LEE C, et al." in gbt3
    assert "DOI: 10.1234/acl.2025" in gbt3
    assert format_inline_apa7(m3) == "(Smith et al., 2025)"
    assert "https://doi.org/10.1234/acl.2025" in format_apa7(m3)

    # 5. Chinese 1 author journal
    m4 = CitationMeta(
        authors=["张三"],
        title="面向双栏论文的解析方法",
        year=2024,
        venue="计算机学报",
        venue_type="journal",
    )
    assert format_gbt7714(m4, 1) == "[1] 张三. 面向双栏论文的解析方法[J]. 计算机学报, 2024."
    assert format_inline_apa7(m4) == "(张三, 2024)"

    # 6. Chinese 4 authors -> 等
    m5 = CitationMeta(
        authors=["张三", "李四", "王五", "赵六"], title="中文综述", year=2025, venue="软件学报"
    )
    assert "张三, 李四, 王五, 等." in format_gbt7714(m5, 2)
    assert format_inline_apa7(m5) == "(张三等, 2025)"

    # 7. Anonymous fallback & APA alphabetical sorting
    m6 = CitationMeta(
        authors=[], title="Anonymous Preprint", year=None, venue=None, venue_type="preprint"
    )
    assert "[EB/OL]" in format_gbt7714(m6, 1)
    bib_apa = format_bibliography([m1, m2], style="apa")
    assert bib_apa[0].startswith("Devlin") and bib_apa[1].startswith("Vaswani")
