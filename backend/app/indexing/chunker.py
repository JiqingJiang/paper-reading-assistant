"""Structure-aware and fixed-window chunking strategies (specs/04 §1)."""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from app.domain.chunk import Chunk, ChunkKind
from app.domain.document import Block, BlockType, ParsedDocument, Span
from app.indexing.tokenizer import count_tokens

INDEX_EXCLUDED_TYPES = {
    BlockType.PAGE_HEADER,
    BlockType.PAGE_FOOTER,
    BlockType.PAGE_NUMBER,
    BlockType.TOC,
    BlockType.AUTHOR_INFO,
    BlockType.REFERENCE_ITEM,
}

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；!?])\s*|(?<=\.)\s+(?=[A-Z0-9\u4e00-\u9fff])")


def compute_index_version(strategy: str, embedding_model: str) -> str:
    raw = f"{strategy}:{embedding_model}:v1"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _make_embed_text(
    short_title: str, section_path: list[str], text: str, include_header: bool
) -> str:
    if not include_header:
        return text
    sec = " > ".join(section_path) if section_path else "正文"
    return f"{short_title} | {sec}\n{text}"


def _split_long_text(text: str, max_tokens: int) -> list[str]:
    if count_tokens(text) <= max_tokens:
        return [text]
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    if len(sentences) <= 1:
        # Hard split by characters if no sentence boundary
        step = max(100, int(len(text) * (max_tokens / max(1, count_tokens(text)))))
        return [text[i : i + step] for i in range(0, len(text), step)]

    parts: list[str] = []
    buf: list[str] = []
    buf_tokens = 0
    for sent in sentences:
        t = count_tokens(sent)
        if buf and buf_tokens + t > max_tokens:
            parts.append(" ".join(buf))
            buf = [sent]
            buf_tokens = t
        else:
            buf.append(sent)
            buf_tokens += t
    if buf:
        parts.append(" ".join(buf))
    return parts


def _chunk_fixed(
    doc: ParsedDocument,
    short_title: str,
    index_version: str,
    *,
    window_tokens: int = 512,
    overlap_tokens: int = 64,
    include_header: bool = False,
) -> list[Chunk]:
    active = sorted(
        [b for b in doc.blocks if b.order >= 0 and b.type not in INDEX_EXCLUDED_TYPES],
        key=lambda b: b.order,
    )
    if not active:
        return []
    full_text = "\n\n".join(b.text for b in active if b.text.strip())
    words = full_text.split()
    if not words:
        return []

    chunks: list[Chunk] = []
    step = max(1, window_tokens - overlap_tokens)
    seq = 0
    first_span = active[0].spans[0]
    for start in range(0, len(words), step):
        seg = " ".join(words[start : start + window_tokens]).strip()
        if not seg:
            continue
        chunks.append(
            Chunk(
                id=f"{doc.paper_id}:c{seq}",
                paper_id=doc.paper_id,
                seq=seq,
                kind="text",
                block_ids=[b.id for b in active],
                spans=[first_span],
                section_path=[],
                text=seg,
                embed_text=_make_embed_text(short_title, [], seg, include_header),
                token_count=count_tokens(seg),
                lang=doc.metadata.lang,
                page_start=first_span.page,
                page_end=active[-1].spans[-1].page,
                index_version=index_version,
            )
        )
        seq += 1
        if start + window_tokens >= len(words):
            break
    return chunks


def chunk_document(
    doc: ParsedDocument,
    *,
    strategy: Literal["structure", "fixed"] = "structure",
    embedding_model: str = "BAAI/bge-m3",
    include_context_header: bool = True,
    target_tokens: int = 450,
    max_tokens: int = 800,
) -> list[Chunk]:
    """Chunk a ParsedDocument according to `structure` or `fixed` strategy."""
    short_title = (doc.metadata.title or doc.paper_id)[:80]
    index_version = compute_index_version(strategy, embedding_model)

    if strategy == "fixed":
        return _chunk_fixed(doc, short_title, index_version, include_header=include_context_header)

    active = sorted(
        [b for b in doc.blocks if b.order >= 0 and b.type not in INDEX_EXCLUDED_TYPES],
        key=lambda b: b.order,
    )
    by_id = {b.id: b for b in doc.blocks}
    chunks: list[Chunk] = []
    seq = 0

    buf_blocks: list[Block] = []
    buf_section: list[str] = []
    buf_tokens = 0

    def flush_buffer() -> None:
        nonlocal seq, buf_blocks, buf_section, buf_tokens
        if not buf_blocks:
            return
        text = "\n\n".join(b.text for b in buf_blocks if b.text.strip()).strip()
        if not text:
            buf_blocks = []
            buf_tokens = 0
            return
        spans: list[Span] = [sp for b in buf_blocks for sp in b.spans]
        block_ids = [b.id for b in buf_blocks]
        pages = [sp.page for sp in spans]
        lang = buf_blocks[0].lang
        has_eq = any(b.type == BlockType.EQUATION for b in buf_blocks)
        kind: ChunkKind = "equation_context" if has_eq else "text"

        for part in _split_long_text(text, max_tokens=1000 if has_eq else max_tokens):
            chunks.append(
                Chunk(
                    id=f"{doc.paper_id}:c{seq}",
                    paper_id=doc.paper_id,
                    seq=seq,
                    kind=kind,
                    block_ids=block_ids,
                    spans=spans,
                    section_path=list(buf_section),
                    text=part,
                    embed_text=_make_embed_text(
                        short_title, buf_section, part, include_context_header
                    ),
                    token_count=count_tokens(part),
                    lang=lang,
                    page_start=min(pages),
                    page_end=max(pages),
                    index_version=index_version,
                )
            )
            seq += 1

        buf_blocks = []
        buf_tokens = 0

    for blk in active:
        if blk.type in {
            BlockType.TITLE,
            BlockType.HEADING,
            BlockType.TABLE_CAPTION,
            BlockType.FIGURE_CAPTION,
        }:
            # Section boundary flushes accumulated prose
            if blk.type == BlockType.HEADING:
                flush_buffer()
                buf_section = list(blk.section_path)
            continue

        if blk.type == BlockType.ABSTRACT:
            flush_buffer()
            text = blk.text.strip()
            if text:
                chunks.append(
                    Chunk(
                        id=f"{doc.paper_id}:c{seq}",
                        paper_id=doc.paper_id,
                        seq=seq,
                        kind="abstract",
                        block_ids=[blk.id],
                        spans=list(blk.spans),
                        section_path=["Abstract"],
                        text=text,
                        embed_text=_make_embed_text(
                            short_title, ["Abstract"], text, include_context_header
                        ),
                        token_count=count_tokens(text),
                        lang=blk.lang,
                        page_start=blk.spans[0].page,
                        page_end=blk.spans[-1].page,
                        index_version=index_version,
                    )
                )
                seq += 1
            continue

        if blk.type == BlockType.TABLE:
            flush_buffer()
            cap = by_id.get(blk.caption_block_id or "")
            parts = []
            spans = list(blk.spans)
            b_ids = [blk.id]
            if cap and cap.text.strip():
                parts.append(cap.text.strip())
                spans = [*cap.spans, *spans]
                b_ids = [cap.id, *b_ids]
            parts.append(blk.text.strip())
            text = "\n".join(p for p in parts if p)
            if text:
                chunks.append(
                    Chunk(
                        id=f"{doc.paper_id}:c{seq}",
                        paper_id=doc.paper_id,
                        seq=seq,
                        kind="table",
                        block_ids=b_ids,
                        spans=spans,
                        section_path=list(blk.section_path),
                        text=text,
                        embed_text=_make_embed_text(
                            short_title, blk.section_path, text, include_context_header
                        ),
                        token_count=count_tokens(text),
                        lang=blk.lang,
                        page_start=min(s.page for s in spans),
                        page_end=max(s.page for s in spans),
                        index_version=index_version,
                    )
                )
                seq += 1
            continue

        if blk.type == BlockType.FIGURE:
            flush_buffer()
            cap = by_id.get(blk.caption_block_id or "")
            parts = []
            spans = list(blk.spans)
            b_ids = [blk.id]
            if cap and cap.text.strip():
                parts.append(cap.text.strip())
                spans = [*cap.spans, *spans]
                b_ids = [cap.id, *b_ids]
            if blk.description:
                parts.append(f"[机器描述] {blk.description}")
            text = "\n".join(parts).strip() or blk.text.strip()
            if text:
                chunks.append(
                    Chunk(
                        id=f"{doc.paper_id}:c{seq}",
                        paper_id=doc.paper_id,
                        seq=seq,
                        kind="figure",
                        block_ids=b_ids,
                        spans=spans,
                        section_path=list(blk.section_path),
                        text=text,
                        embed_text=_make_embed_text(
                            short_title, blk.section_path, text, include_context_header
                        ),
                        token_count=count_tokens(text),
                        lang=blk.lang,
                        page_start=min(s.page for s in spans),
                        page_end=max(s.page for s in spans),
                        index_version=index_version,
                    )
                )
                seq += 1
            continue

        if blk.type == BlockType.EQUATION:
            # Attach equation to preceding paragraph buffer (allow up to 1000 tokens)
            if buf_blocks and buf_tokens + count_tokens(blk.text) <= 1000:
                buf_blocks.append(blk)
                buf_tokens += count_tokens(blk.text)
            else:
                flush_buffer()
                buf_section = list(blk.section_path)
                buf_blocks = [blk]
                buf_tokens = count_tokens(blk.text)
            continue

        # Standard prose block: never cross section boundaries
        if buf_blocks and blk.section_path != buf_section:
            flush_buffer()
        if not buf_blocks:
            buf_section = list(blk.section_path)

        t_cnt = count_tokens(blk.text)
        if buf_blocks and (buf_tokens + t_cnt > max_tokens or buf_tokens >= target_tokens):
            flush_buffer()
            buf_section = list(blk.section_path)

        buf_blocks.append(blk)
        buf_tokens += t_cnt

    flush_buffer()

    # Index reference entries in compact grouped chunks so multi-fragment queries
    # combining body sections + bibliography can retrieve cited papers accurately.
    ref_blocks = sorted(
        [
            b
            for b in doc.blocks
            if b.order >= 0 and b.type == BlockType.REFERENCE_ITEM and b.text.strip()
        ],
        key=lambda b: b.order,
    )
    if ref_blocks:
        r_buf: list[Block] = []
        r_tokens = 0

        def flush_refs() -> None:
            nonlocal seq, r_buf, r_tokens
            if not r_buf:
                return
            r_text = "\n".join(b.text.strip() for b in r_buf if b.text.strip())
            if r_text:
                r_spans = [sp for b in r_buf for sp in b.spans]
                r_pages = [sp.page for sp in r_spans] or [0]
                chunks.append(
                    Chunk(
                        id=f"{doc.paper_id}:c{seq}",
                        paper_id=doc.paper_id,
                        seq=seq,
                        kind="text",
                        block_ids=[b.id for b in r_buf],
                        spans=r_spans,
                        section_path=["References"],
                        text=r_text,
                        embed_text=_make_embed_text(
                            short_title, ["References"], r_text, include_context_header
                        ),
                        token_count=count_tokens(r_text),
                        lang=r_buf[0].lang,
                        page_start=min(r_pages),
                        page_end=max(r_pages),
                        index_version=index_version,
                    )
                )
                seq += 1
            r_buf = []
            r_tokens = 0

        for rb in ref_blocks:
            rt = count_tokens(rb.text)
            if r_buf and r_tokens + rt > 320:
                flush_refs()
            r_buf.append(rb)
            r_tokens += rt
        flush_refs()

    return chunks
