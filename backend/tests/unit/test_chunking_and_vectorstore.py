"""Unit tests for M3 chunking, Qdrant tenant isolation, citation parsing & strict mode."""

from __future__ import annotations

import pytest

from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.answering.postprocess import parse_answer_sentences, split_sentences
from app.answering.verifier import apply_strict_mode
from app.config import Settings
from app.domain.citation import AnswerSentence, SentenceVerdict
from app.domain.document import BBox, Block, BlockType, Page, PaperMetadata, ParsedDocument, Span
from app.indexing.chunker import chunk_document


def _make_doc() -> ParsedDocument:
    sp0 = Span(page=0, bbox=BBox(x0=50, y0=100, x1=500, y1=150))
    return ParsedDocument(
        paper_id="p1",
        parser="pymupdf_layout",
        parser_version="2.2",
        pages=[Page(index=0, width=595, height=842)],
        metadata=PaperMetadata(title="Adaptive Retrieval Paper", lang="en"),
        blocks=[
            Block(
                id="p1:0:0",
                type=BlockType.PAGE_HEADER,
                order=-1,
                spans=[sp0],
                text="Running Header",
            ),
            Block(id="p1:0:1", type=BlockType.TOC, order=0, spans=[sp0], text="1 Intro .... 1"),
            Block(
                id="p1:0:2",
                type=BlockType.ABSTRACT,
                order=1,
                spans=[sp0],
                text="Abstract content here.",
            ),
            Block(
                id="p1:0:3",
                type=BlockType.HEADING,
                order=2,
                spans=[sp0],
                text="1 Intro",
                heading_level=1,
                section_path=["1 Intro"],
            ),
            Block(
                id="p1:0:4",
                type=BlockType.PARAGRAPH,
                order=3,
                spans=[sp0],
                text="Intro paragraph.",
                section_path=["1 Intro"],
            ),
            Block(
                id="p1:0:5",
                type=BlockType.HEADING,
                order=4,
                spans=[sp0],
                text="2 Method",
                heading_level=1,
                section_path=["2 Method"],
            ),
            Block(
                id="p1:0:6",
                type=BlockType.PARAGRAPH,
                order=5,
                spans=[sp0],
                text="Method details.",
                section_path=["2 Method"],
            ),
            Block(
                id="p1:0:7",
                type=BlockType.TABLE,
                order=6,
                spans=[sp0],
                text="| A | B |",
                section_path=["2 Method"],
            ),
            Block(
                id="p1:0:8",
                type=BlockType.REFERENCE_ITEM,
                order=7,
                spans=[sp0],
                text="[1] Ref item",
            ),
        ],
    )


def test_structure_chunking_rules_and_fixed_baseline() -> None:
    doc = _make_doc()
    chunks = chunk_document(doc, strategy="structure")
    kinds = [c.kind for c in chunks]
    assert "abstract" in kinds
    assert "table" in kinds
    all_text = " ".join(c.text for c in chunks)
    assert "Running Header" not in all_text
    assert "1 Intro .... 1" not in all_text
    assert "[1] Ref item" in all_text

    # No chunk mixes "1 Intro", "2 Method", and "References"
    text_chunks = [c for c in chunks if c.kind == "text"]
    assert len(text_chunks) == 3
    assert text_chunks[0].section_path == ["1 Intro"]
    assert text_chunks[1].section_path == ["2 Method"]
    assert text_chunks[2].section_path == ["References"]
    assert text_chunks[1].embed_text.startswith("Adaptive Retrieval Paper | 2 Method\n")

    # Fixed strategy works as ablation baseline
    fixed_chunks = chunk_document(doc, strategy="fixed")
    assert len(fixed_chunks) >= 1


def test_qdrant_enforces_mandatory_user_id_filter() -> None:
    store = QdrantVectorStore(Settings(app_env="test"), in_memory=True)
    store.upsert_chunks(
        user_id="user-A",
        paper_id="paper-1",
        records=[
            {
                "chunk_id": "paper-1:c0",
                "dense": [1.0, 0.0, 0.0, 0.0],
                "sparse": ([1, 2], [0.8, 0.6]),
                "kind": "text",
                "lang": "en",
                "section_path": ["1 Intro"],
                "page_start": 0,
                "page_end": 0,
                "index_version": "v1",
            }
        ],
    )

    with pytest.raises(ValueError, match="user_id"):
        store.search_dense(user_id="", query_vector=[1.0, 0.0, 0.0, 0.0])

    # Cross-tenant search returns empty
    assert store.search_dense(user_id="user-B", query_vector=[1.0, 0.0, 0.0, 0.0]) == []
    # Same-tenant search finds the chunk
    hits = store.search_dense(user_id="user-A", query_vector=[1.0, 0.0, 0.0, 0.0])
    assert len(hits) == 1 and hits[0][0] == "paper-1:c0"


def test_sentence_splitting_citation_cleanup_and_strict_mode() -> None:
    text = "Vaswani et al. achieve 92.3 F1 [1][99]. 第二句引用有效 [2]。"
    cleaned, sentences, invalid_count = parse_answer_sentences(text, valid_evidence_ids={1, 2})
    assert invalid_count == 1
    assert "[99]" not in cleaned
    assert len(sentences) == 2
    assert sentences[0].citation_ids == [1]
    assert sentences[1].citation_ids == [2]
    assert len(split_sentences("A score of 0.89 is reported in Fig. 1. Next sentence.")) == 2

    # Strict mode removes unsupported & uncited sentences
    s_list = [
        AnswerSentence(idx=0, text="Valid sentence [1].", citation_ids=[1], is_factual=True),
        AnswerSentence(idx=1, text="Hallucinated claim [2].", citation_ids=[2], is_factual=True),
    ]
    v_list = [
        SentenceVerdict(sentence_idx=0, label="supported", quotes=[]),
        SentenceVerdict(sentence_idx=1, label="unsupported", quotes=[], reason="No evidence"),
    ]
    strict_text, removed = apply_strict_mode(s_list, v_list)
    assert removed == 1
    assert "Valid sentence [1]." in strict_text
    assert "Hallucinated claim" not in strict_text
