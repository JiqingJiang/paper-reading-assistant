"""Unit tests for P1–P14 post-processing steps (specs/03-document-parsing.md §8)."""

from __future__ import annotations

from app.domain.document import BBox, Block, BlockType, Page, Span
from app.parsing.postprocess import (
    detect_text_lang,
    p1_normalize_coords,
    p2_filter_headers_footers,
    p3_repair_reading_order,
    p4_fix_linebreaks_hyphens,
    p5_merge_cross_blocks,
    p6_build_section_hierarchy,
    p7_detect_special_sections,
    p8_bind_captions,
    p10_detect_language,
    p11_expand_table_grid,
)


def _blk(
    bid: str,
    text: str,
    *,
    page: int = 0,
    bbox: tuple[float, float, float, float] = (50, 100, 500, 140),
    btype: BlockType = BlockType.PARAGRAPH,
    order: int = 0,
    table_html: str | None = None,
) -> Block:
    return Block(
        id=bid,
        type=btype,
        order=order,
        spans=[Span(page=page, bbox=BBox(x0=bbox[0], y0=bbox[1], x1=bbox[2], y1=bbox[3]))],
        text=text,
        table_html=table_html,
    )


def test_p1_normalize_coords_clamps_out_of_bounds() -> None:
    pages = [Page(index=0, width=595, height=842)]
    b = _blk("p:0:0", "text", bbox=(-10, -5, 650, 900))
    res = p1_normalize_coords([b], pages)
    bb = res[0].spans[0].bbox
    assert (bb.x0, bb.y0, bb.x1, bb.y1) == (0.0, 0.0, 595.0, 842.0)


def test_p2_filter_headers_footers_and_page_numbers() -> None:
    pages = [Page(index=i, width=595, height=842) for i in range(4)]
    blocks = [
        _blk("h0", "IEEE Transactions 2026", page=0, bbox=(50, 20, 500, 40), order=0),
        _blk("h1", "IEEE Transactions 2026", page=1, bbox=(50, 20, 500, 40), order=1),
        _blk("f0", "1", page=0, bbox=(280, 800, 310, 825), order=2),
        _blk("f1", "iv", page=1, bbox=(280, 800, 310, 825), order=3),
        _blk("f2", "第 3 页", page=2, bbox=(260, 800, 330, 825), order=4),
        _blk("body", "Real body paragraph content", page=0, bbox=(50, 200, 500, 250), order=5),
    ]
    out = {b.id: b for b in p2_filter_headers_footers(blocks, pages)}
    assert out["h0"].type == BlockType.PAGE_HEADER and out["h0"].order == -1
    assert out["h1"].type == BlockType.PAGE_HEADER and out["h1"].order == -1
    assert out["f0"].type == BlockType.PAGE_NUMBER and out["f0"].order == -1
    assert out["f1"].type == BlockType.PAGE_NUMBER and out["f1"].order == -1
    assert out["f2"].type == BlockType.PAGE_NUMBER and out["f2"].order == -1
    assert out["body"].type == BlockType.PARAGRAPH and out["body"].order == 5


def test_p3_reading_order_single_double_and_d3_mixed_columns() -> None:
    pages = [Page(index=0, width=595, height=842)]
    # Deliberately interleaved D3 mixed layout: title + top 2 cols + mid banner + bottom 2 cols
    blocks = [
        _blk("title", "Title", bbox=(50, 60, 545, 95), order=0),
        _blk("top_r", "Top Right", bbox=(320, 120, 545, 200), order=1),
        _blk("top_l", "Top Left", bbox=(50, 120, 275, 200), order=2),
        _blk("banner", "Full Banner", bbox=(50, 240, 545, 310), order=3),
        _blk("bot_r", "Bot Right", bbox=(320, 350, 545, 430), order=4),
        _blk("bot_l", "Bot Left", bbox=(50, 350, 275, 430), order=5),
    ]
    repaired, updated_pages, dist, warnings = p3_repair_reading_order(
        blocks, pages, order_repair="auto"
    )
    active_ids = [b.id for b in sorted(repaired, key=lambda x: x.order) if b.order >= 0]
    assert updated_pages[0].columns_detected == 2
    assert dist > 0.0
    # When dist <= 0.3 with 2 swaps out of 15 pairs, verify stronger disorder triggers auto-repair:
    bad_order = [
        _blk("bot_r", "Bot Right", bbox=(320, 350, 545, 430), order=0),
        _blk("top_r", "Top Right", bbox=(320, 120, 545, 200), order=1),
        _blk("banner", "Full Banner", bbox=(50, 240, 545, 310), order=2),
        _blk("bot_l", "Bot Left", bbox=(50, 350, 275, 430), order=3),
        _blk("top_l", "Top Left", bbox=(50, 120, 275, 200), order=4),
        _blk("title", "Title", bbox=(50, 60, 545, 95), order=5),
    ]
    repaired2, _, dist2, warnings2 = p3_repair_reading_order(bad_order, pages, order_repair="auto")
    assert dist2 > 0.3
    assert warnings2
    assert [b.id for b in sorted(repaired2, key=lambda x: x.order)] == [
        "title",
        "top_l",
        "top_r",
        "banner",
        "bot_l",
        "bot_r",
    ]
    # ORDER_REPAIR=off keeps original order
    kept, _, dist_off, _ = p3_repair_reading_order(bad_order, pages, order_repair="off")
    assert dist_off > 0.3
    assert [b.id for b in sorted(kept, key=lambda x: x.order)][0] == "bot_r"
    assert len(active_ids) == 6
    assert isinstance(warnings, list)


def test_p4_fix_linebreaks_hyphens_en_zh_and_compounds() -> None:
    cases = [
        _blk("c1", "informa-\ntion retrieval"),
        _blk("c2", "state-of-the-\nart model"),
        _blk("c3", "中文段落断行\n不应插入空格"),
        _blk("c4", "使用Transformer\n模型进行编码"),
        _blk("c5", "hello\nworld", btype=BlockType.CODE),
    ]
    out = {b.id: b.text for b in p4_fix_linebreaks_hyphens(cases)}
    assert out["c1"] == "information retrieval"
    assert out["c2"] == "state-of-the-art model"
    assert out["c3"] == "中文段落断行不应插入空格"
    assert out["c4"] == "使用Transformer 模型进行编码"
    assert out["c5"] == "hello\nworld"


def test_p5_merge_cross_column_and_cross_page_paragraphs() -> None:
    blocks = [
        _blk("a1", "This sentence continues across", page=0, bbox=(50, 600, 270, 750), order=0),
        _blk("a2", "the column boundary.", page=0, bbox=(320, 100, 540, 180), order=1),
        _blk("b1", "中文跨页句子未结束", page=0, bbox=(320, 650, 540, 760), order=2),
        _blk("b2", "在下一页继续完成。", page=1, bbox=(50, 100, 270, 150), order=3),
        _blk("c1", "Complete sentence.", page=1, bbox=(50, 200, 270, 240), order=4),
        _blk("c2", "Next paragraph starts fresh.", page=1, bbox=(320, 100, 540, 140), order=5),
    ]
    merged = p5_merge_cross_blocks(blocks)
    texts = [b.text for b in merged]
    assert "This sentence continues across the column boundary." in texts
    assert "中文跨页句子未结束在下一页继续完成。" in texts
    assert len(merged[0].spans) == 2
    assert len(merged[1].spans) == 2
    assert "Complete sentence." in texts


def test_p6_build_section_hierarchy_zh_and_en() -> None:
    blocks = [
        _blk("h1", "第一章 绪论", order=0),
        _blk("h2", "1.1 研究背景", order=1),
        _blk("p1", "正文内容。", order=2),
        _blk("h3", "1.1.1 问题定义", order=3),
        _blk("p2", "子节正文。", order=4),
        _blk("h4", "2. Method", order=5),
        _blk("p3", "English section body.", order=6),
    ]
    out = {b.id: b for b in p6_build_section_hierarchy(blocks)}
    assert out["h1"].type == BlockType.HEADING and out["h1"].heading_level == 1
    assert out["h2"].heading_level == 2
    assert out["p1"].section_path == ["第一章 绪论", "1.1 研究背景"]
    assert out["p2"].section_path == ["第一章 绪论", "1.1 研究背景", "1.1.1 问题定义"]
    assert out["p3"].section_path == ["2. Method"]


def test_p7_detect_special_sections_abstract_keywords_refs_toc() -> None:
    blocks = [
        _blk("t0", "目录", page=0, order=0),
        _blk("t1", "第一章 绪论 ........ 1", page=0, order=1),
        _blk("t2", "第二章 方法 ........ 5", page=0, order=2),
        _blk("t3", "第三章 实验 ........ 12", page=0, order=3),
        _blk(
            "ab", "Abstract: This paper introduces a reliable scholarly assistant.", page=1, order=4
        ),
        _blk("kw", "关键词：检索；引用", page=1, order=5),
        _blk("rh", "References", page=2, order=6),
        _blk("r1", "[1] Vaswani et al. Attention Is All You Need. 2017.", page=2, order=7),
    ]
    out = {b.id: b for b in p7_detect_special_sections(blocks)}
    assert out["t1"].type == BlockType.TOC
    assert out["ab"].type == BlockType.ABSTRACT
    assert out["kw"].type == BlockType.KEYWORDS
    assert out["r1"].type == BlockType.REFERENCE_ITEM


def test_p8_p10_p11_captions_language_and_table_grid() -> None:
    blocks = [
        _blk("fig", "[Figure]", bbox=(50, 100, 300, 250), btype=BlockType.FIGURE, order=0),
        _blk("fc", "图 1 系统架构图", bbox=(50, 260, 300, 280), order=1),
        _blk(
            "tbl",
            "table",
            bbox=(50, 320, 500, 420),
            btype=BlockType.TABLE,
            order=2,
            table_html="<table><tr><th colspan='2'>Metric</th></tr><tr><td>F1</td><td>0.88</td></tr></table>",
        ),
        _blk("tc", "Table 1: Main results.", bbox=(50, 300, 500, 315), order=3),
        _blk("mix", "我们提出了 Transformer 模型", order=4),
    ]
    b1 = p8_bind_captions(blocks)
    b2 = p10_detect_language(b1)
    b3 = p11_expand_table_grid(b2)
    by_id = {b.id: b for b in b3}
    assert by_id["fig"].caption_block_id == "fc"
    assert by_id["tbl"].caption_block_id == "tc"
    assert by_id["tbl"].table_cells == [["Metric", "Metric"], ["F1", "0.88"]]
    assert by_id["fc"].lang == "zh"
    assert by_id["tc"].lang == "en"
    assert detect_text_lang("我们提出了 Transformer 模型") in ("zh", "mixed")
    assert detect_text_lang("12345 !!!") == "other"
