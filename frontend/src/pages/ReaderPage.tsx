import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Layers,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  RefreshCw,
  Undo2,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api, type CitationItem, type ParsedBlock } from "@/api/client";
import { EditPaperModal } from "@/components/EditPaperModal";
import { PdfPageCanvas, type HighlightBox } from "@/components/PdfPageCanvas";
import { ParsedPanel } from "@/components/ParsedPanel";
import { QaPanel, type PendingQaPrompt } from "@/components/QaPanel";
import { PaperCardPanel } from "@/components/PaperCardPanel";
import { PaperNotesPanel } from "@/components/PaperNotesPanel";
import { ResizeHandle, useResizableWidth } from "@/components/ResizableHandle";

type RightTab = "qa" | "card" | "parsed" | "notes";
type LeftTab = "outline" | "media";

const OUTLINE_NOISE_RE =
  /(?:^[([\s]*\d+[a-z]?[\s]*[)\]]$)|(^[a-zA-Z]\d{1,2}$)|[∂∑∫≈≠≤≥∈∀∃;{}。\uf000-\uf8ff]|=\s*[A-Za-z0-9(]|_[a-zA-Z0-9]|^(?:Algorithm|Listing)\s+\d+/;
const OUTLINE_ROMAN_L1_RE =
  /^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\.\s+[A-Za-z\u4e00-\u9fff]/;
const OUTLINE_CN_L1_RE =
  /^(?:第[一二三四五六七八九十百\d]+[章节部分](?:\s+\S|\s*$)|[一二三四五六七八九十]+、\s*\S)/;
const OUTLINE_CN_L2_RE = /^[（(][一二三四五六七八九十\d]+[)）]\s*[^。；，：]{2,28}$/;
const OUTLINE_NUM_L1_RE =
  /^(?:[1-9]|1\d|20)\.?\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])/;
const OUTLINE_NUM_L2_RE =
  /^(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.?\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])/;
const OUTLINE_ALPHA_L2_RE = /^[A-Z]\.\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])/;
const OUTLINE_NUM_L3_RE =
  /^(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.?\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])/;
const OUTLINE_STANDARD_RE =
  /^(?:abstract|introduction|background|preliminar(?:y|ies)|related\s+work|method(?:ology|s)?|approach|problem\s+formulation|experiments?|evaluation|results?|discussion|limitations?|conclusions?|acknowledg(?:e)?ments?|references|bibliography|appendix(?:\s+[A-Z0-9]+)?|摘\s*要|引\s*言|绪\s*论|相关工作|研究方法|实验(?:结果|分析)?|讨\s*论|结\s*论|致\s*谢|参考文献|附\s*录)$/i;
const STRICT_FIG_CAP_RE =
  /^(?:(?:Figure|Fig\.?)\s*\d+(?:\.\d+)?(?:\s*[a-zA-Z])?\s*[:.：—-]|图\s*\d+(?:[.-]\d+)?(?:\s|$|[:：.]))/i;
const STRICT_TAB_CAP_RE =
  /^(?:(?:Table|Tab\.?)\s*(?:[IVXLCDM]+|\d+(?:\.\d+)?)(?:\s*[:.：—-]|\s*$)|表\s*\d+(?:[.-]\d+)?(?:\s|$|[:：.]))/i;

function isValidOutlineText(text: string): boolean {
  const s = text.trim();
  if (s.length < 3 || s.length > 100 || s.includes("\n")) return false;
  if (OUTLINE_NOISE_RE.test(s)) return false;
  if (STRICT_FIG_CAP_RE.test(s) || STRICT_TAB_CAP_RE.test(s)) return false;
  if (/[.。,，;；]$/.test(s)) return false;
  return true;
}

function inferOutlineLevel(text: string, romanPaper: boolean): number | null {
  const s = text.trim();
  if (!isValidOutlineText(s)) return null;
  if (OUTLINE_CN_L1_RE.test(s) || OUTLINE_ROMAN_L1_RE.test(s) || OUTLINE_STANDARD_RE.test(s)) {
    return 1;
  }
  if (OUTLINE_CN_L2_RE.test(s)) return 2;
  if (!romanPaper) {
    if (OUTLINE_NUM_L3_RE.test(s)) return 3;
    if (OUTLINE_NUM_L2_RE.test(s) || OUTLINE_ALPHA_L2_RE.test(s)) return 2;
    if (OUTLINE_NUM_L1_RE.test(s)) return 1;
  } else if (OUTLINE_ALPHA_L2_RE.test(s)) {
    return 2;
  }
  return null;
}

type RectBox = { x0: number; y0: number; x1: number; y1: number };

function boxesOverlapOrNear(a: RectBox, b: RectBox, dx = 4, dy = 4): boolean {
  return !(a.x1 + dx < b.x0 || b.x1 + dx < a.x0 || a.y1 + dy < b.y0 || b.y1 + dy < a.y0);
}

function boxesInteriorOverlap(a: RectBox, b: RectBox, minOverlap = 18): boolean {
  const ox = Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0);
  const oy = Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0);
  return ox >= minOverlap && oy >= minOverlap;
}

function sameColumnOrSpan(a: RectBox, b: RectBox, mid: number, isSingleCol: boolean): boolean {
  if (isSingleCol) return true;
  const aLeft = a.x1 <= mid + 4;
  const aRight = a.x0 >= mid - 4;
  const bLeft = b.x1 <= mid + 4;
  const bRight = b.x0 >= mid - 4;
  if ((aLeft && bRight) || (aRight && bLeft)) return false;
  return true;
}

function detectSingleColPage(pageBlocks: ParsedBlock[], pw: number): boolean {
  const mid = pw / 2;
  let wideProse = 0;
  let colProse = 0;
  for (const b of pageBlocks) {
    if (b.type !== "paragraph" || !b.spans.length) continue;
    const bb = b.spans[0].bbox;
    const w = bb.x1 - bb.x0;
    const len = b.text.trim().length;
    if (len < 60) continue;
    if (w >= pw * 0.58 && bb.x0 < pw * 0.4 && bb.x1 > pw * 0.6) {
      wideProse++;
    } else if (bb.x1 <= mid + 8 || bb.x0 >= mid - 8) {
      colProse++;
    }
  }
  return wideProse >= 2 && wideProse > colProse;
}

const SEC_STOP_RE =
  /^(?:(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\.\s+[A-Za-z]|[A-Z]\.\s+[A-Z]|(?:[1-9]|1\d|20)(?:\.(?:[1-9]|1\d|20))?\.?\s+(?:[A-Z]|[\u4e00-\u9fff])|第[一二三四五六七八九十\d]+[章节])/;

function isHeadingStop(bb: RectBox, firstLine: string, colX0: number, romanPaper: boolean): boolean {
  if (!SEC_STOP_RE.test(firstLine)) return false;
  if (OUTLINE_ROMAN_L1_RE.test(firstLine)) return true;
  if (romanPaper && /^\d/.test(firstLine)) return false;
  return bb.x0 <= colX0 + 36;
}

function isBodyProseStop(blk: ParsedBlock, colW: number): boolean {
  if (!blk.spans.length) return false;
  const bb = blk.spans[0].bbox;
  const w = bb.x1 - bb.x0;
  const h = bb.y1 - bb.y0;
  if (blk.type === "table") return h >= 28 && w >= colW * 0.45;
  if (blk.type !== "paragraph") return false;
  const txt = blk.text.trim();
  if (txt.length < 120 || w < colW * 0.65 || h < 22) return false;
  const letters = (txt.match(/[A-Za-z\u4e00-\u9fff]/g) ?? []).length;
  const digits = (txt.match(/\d/g) ?? []).length;
  return letters / Math.max(1, txt.length) >= 0.55 && digits / Math.max(1, txt.length) < 0.15;
}

function computeCaptionAnchoredBox(
  cap: ParsedBlock,
  pageBlocks: ParsedBlock[],
  pw: number,
  ph: number,
  romanPaper: boolean
): RectBox | null {
  const cb = cap.spans[0]?.bbox;
  if (!cb) return null;
  const mid = pw / 2;
  const isSingleCol = detectSingleColPage(pageBlocks, pw);
  const isFull = isSingleCol || (cb.x0 < mid - 20 && cb.x1 > mid + 20);
  const colX0 = isFull ? 36 : (cb.x0 + cb.x1) / 2 < mid ? 36 : mid + 6;
  const colX1 = isFull ? pw - 36 : (cb.x0 + cb.x1) / 2 < mid ? mid - 6 : pw - 36;
  const colW = Math.max(1, colX1 - colX0);

  let yTop = ph * 0.065;
  for (const b of pageBlocks) {
    if (b.id === cap.id || !b.spans.length) continue;
    const bb = b.spans[0].bbox;
    if (bb.y1 >= cb.y0 - 4) continue;
    if (Math.min(bb.x1, colX1) - Math.max(bb.x0, colX0) < 20) continue;
    const first = b.text.trim().split("\n")[0]?.trim() ?? "";
    const isStop =
      STRICT_FIG_CAP_RE.test(first) ||
      STRICT_TAB_CAP_RE.test(first) ||
      (b.type === "heading" && isHeadingStop(bb, first, colX0, romanPaper)) ||
      isBodyProseStop(b, colW);
    if (isStop && bb.y1 + 6 > yTop) {
      yTop = bb.y1 + 6;
    }
  }
  const y1 = cb.y0 - 4;
  if (y1 - yTop < 36) return null;
  return { x0: colX0, y0: yTop, x1: colX1, y1 };
}

function computeCaptionAnchoredTableBox(
  cap: ParsedBlock,
  pageBlocks: ParsedBlock[],
  pw: number,
  ph: number,
  romanPaper: boolean
): RectBox | null {
  const cb = cap.spans[0]?.bbox;
  if (!cb) return null;
  const mid = pw / 2;
  const isSingleCol = detectSingleColPage(pageBlocks, pw);
  const isFull = isSingleCol || (cb.x0 < mid - 20 && cb.x1 > mid + 20);
  const colX0 = isFull ? 36 : (cb.x0 + cb.x1) / 2 < mid ? 36 : mid + 6;
  const colX1 = isFull ? pw - 36 : (cb.x0 + cb.x1) / 2 < mid ? mid - 6 : pw - 36;
  const colW = Math.max(1, colX1 - colX0);

  const yTop = cb.y1 + 4;
  let yBot = ph * 0.92;
  for (const b of pageBlocks) {
    if (b.id === cap.id || !b.spans.length) continue;
    const bb = b.spans[0].bbox;
    if (bb.y0 <= cb.y1 + 1) continue;
    if (Math.min(bb.x1, colX1) - Math.max(bb.x0, colX0) < 20) continue;
    const first = b.text.trim().split("\n")[0]?.trim() ?? "";
    const isStop =
      STRICT_FIG_CAP_RE.test(first) ||
      STRICT_TAB_CAP_RE.test(first) ||
      b.type === "table" ||
      b.type === "figure" ||
      (b.type === "heading" && isHeadingStop(bb, first, colX0, romanPaper)) ||
      isBodyProseStop(b, colW);
    if (isStop && bb.y0 - 6 < yBot) {
      yBot = bb.y0 - 6;
    }
  }
  if (yBot - yTop < 36) return null;

  const inBand = pageBlocks.filter((b) => {
    if (b.id === cap.id || !b.spans.length) return false;
    const bb = b.spans[0].bbox;
    return bb.y0 >= yTop - 4 && bb.y1 <= yBot + 4 && bb.x0 >= colX0 - 8 && bb.x1 <= colX1 + 8;
  });
  if (inBand.length < 2) return null;

  const x0 = Math.max(colX0, Math.min(...inBand.map((b) => b.spans[0].bbox.x0)) - 4);
  const y0 = Math.max(yTop, Math.min(...inBand.map((b) => b.spans[0].bbox.y0)) - 4);
  const x1 = Math.min(colX1, Math.max(...inBand.map((b) => b.spans[0].bbox.x1)) + 4);
  const y1 = Math.min(yBot, Math.max(...inBand.map((b) => b.spans[0].bbox.y1)) + 4);
  if (x1 - x0 < 60 || y1 - y0 < 32) return null;
  return { x0, y0, x1, y1 };
}

function consolidateFigureBlocks(
  blocks: ParsedBlock[],
  pages: { index: number; width: number; height: number }[],
  isV3Layout: boolean
): ParsedBlock[] {
  // v3.0+ backend layout engine is the authoritative single source of truth:
  // never mutate bboxes or synthesize guessed boxes on the frontend.
  if (isV3Layout) {
    const capMap = new Map<string, ParsedBlock>();
    for (const b of blocks) {
      if (b.type === "figure_caption" || b.type === "table_caption") {
        capMap.set(b.id, b);
      }
    }
    return blocks.map((b) => {
      if ((b.type === "figure" || b.type === "table") && b.caption_block_id) {
        const cap = capMap.get(b.caption_block_id);
        if (cap && cap.text.trim()) {
          return { ...b, text: cap.text.trim() };
        }
      }
      return b;
    });
  }

  const pageDims = new Map(pages.map((p) => [p.index, p]));
  const romanPaper =
    blocks.filter(
      (b) =>
        b.order >= 0 &&
        (b.type === "heading" || b.type === "paragraph") &&
        OUTLINE_ROMAN_L1_RE.test(b.text.trim())
    ).length >= 2;

  const captionById = new Map<string, ParsedBlock>();
  const strictFigCaps: ParsedBlock[] = [];
  const strictTabCaps: ParsedBlock[] = [];
  for (const b of blocks) {
    if (b.order < 0 || !b.spans.length) continue;
    const first = b.text.trim().split("\n")[0]?.trim() ?? "";
    if (STRICT_FIG_CAP_RE.test(first)) {
      captionById.set(b.id, b);
      strictFigCaps.push(b);
    } else if (STRICT_TAB_CAP_RE.test(first)) {
      captionById.set(b.id, b);
      strictTabCaps.push(b);
    }
  }

  const blocksByPg = new Map<number, ParsedBlock[]>();
  for (const b of blocks) {
    if (b.order < 0 || !b.spans.length) continue;
    const pg = b.spans[0].page;
    const arr = blocksByPg.get(pg) ?? [];
    arr.push(b);
    blocksByPg.set(pg, arr);
  }

  const nonFigs = blocks.filter((b) => b.type !== "figure");
  const rawFigs = blocks
    .filter((b) => b.type === "figure" && b.order >= 0 && b.spans.length > 0)
    .sort((a, b) => a.order - b.order);

  const byPage = new Map<number, ParsedBlock[]>();
  for (const fg of rawFigs) {
    const pg = fg.spans[0].page;
    const arr = byPage.get(pg) ?? [];
    arr.push(fg);
    byPage.set(pg, arr);
  }

  const mergedFigs: ParsedBlock[] = [];
  const coveredCapIds = new Set<string>();

  for (const [pg, pageFigs] of byPage.entries()) {
    const dim = pageDims.get(pg) ?? { width: 595, height: 842 };
    const mid = dim.width / 2;
    const pgBlocks = blocksByPg.get(pg) ?? [];
    const isSingleCol = detectSingleColPage(pgBlocks, dim.width);
    const groups: ParsedBlock[][] = [];
    for (const fg of pageFigs) {
      const bb = fg.spans[0].bbox;
      let placed = false;
      for (const grp of groups) {
        const rep = grp[0];
        if (
          fg.caption_block_id &&
          rep.caption_block_id &&
          fg.caption_block_id !== rep.caption_block_id &&
          captionById.has(fg.caption_block_id) &&
          captionById.has(rep.caption_block_id)
        ) {
          continue;
        }
        const sameCap = Boolean(
          fg.caption_block_id &&
            rep.caption_block_id &&
            fg.caption_block_id === rep.caption_block_id &&
            captionById.has(fg.caption_block_id)
        );
        const nearAny = grp.some(
          (m) =>
            sameColumnOrSpan(bb, m.spans[0].bbox, mid, isSingleCol) &&
            boxesOverlapOrNear(bb, m.spans[0].bbox, 32, 28)
        );
        if (sameCap || nearAny) {
          grp.push(fg);
          placed = true;
          break;
        }
      }
      if (!placed) groups.push([fg]);
    }

    for (const grp of groups) {
      const primary = grp[0];
      let unionBox = {
        x0: Math.min(...grp.map((g) => g.spans[0].bbox.x0)),
        y0: Math.min(...grp.map((g) => g.spans[0].bbox.y0)),
        x1: Math.max(...grp.map((g) => g.spans[0].bbox.x1)),
        y1: Math.max(...grp.map((g) => g.spans[0].bbox.y1)),
      };
      const cap = primary.caption_block_id ? captionById.get(primary.caption_block_id) : undefined;
      if (cap && STRICT_FIG_CAP_RE.test(cap.text.trim().split("\n")[0]?.trim() ?? "")) {
        const cb = cap.spans[0].bbox;
        if (sameColumnOrSpan(unionBox, cb, mid, isSingleCol)) {
          coveredCapIds.add(cap.id);
          const anchored = computeCaptionAnchoredBox(cap, pgBlocks, dim.width, dim.height, romanPaper);
          if (anchored) {
            unionBox = {
              x0: Math.min(unionBox.x0, anchored.x0),
              y0: Math.min(unionBox.y0, anchored.y0),
              x1: Math.max(unionBox.x1, anchored.x1),
              y1: Math.max(unionBox.y1, anchored.y1),
            };
          }
        }
      }
      const mergedText =
        primary.text && primary.text !== "[Figure]"
          ? primary.text
          : cap
            ? cap.text.trim()
            : "[Figure]";
      mergedFigs.push({
        ...primary,
        text: mergedText,
        spans: [{ page: pg, bbox: unionBox }],
      });
    }
  }

  // Synthesize full-region figure entries for pure-vector figures missed by raster-only extraction
  for (const cap of strictFigCaps) {
    if (coveredCapIds.has(cap.id)) continue;
    const pg = cap.spans[0].page;
    const dim = pageDims.get(pg) ?? { width: 595, height: 842 };
    const mid = dim.width / 2;
    const pgBlocks = blocksByPg.get(pg) ?? [];
    const isSingleCol = detectSingleColPage(pgBlocks, dim.width);
    const anchored = computeCaptionAnchoredBox(cap, pgBlocks, dim.width, dim.height, romanPaper);
    if (!anchored) continue;
    const existingIdx = mergedFigs.findIndex((f) => {
      if (f.spans[0].page !== pg) return false;
      if (f.caption_block_id && f.caption_block_id !== cap.id && captionById.has(f.caption_block_id)) {
        return false;
      }
      return (
        sameColumnOrSpan(f.spans[0].bbox, anchored, mid, isSingleCol) &&
        boxesInteriorOverlap(f.spans[0].bbox, anchored, 18)
      );
    });
    if (existingIdx >= 0) {
      const ex = mergedFigs[existingIdx];
      const eb = ex.spans[0].bbox;
      mergedFigs[existingIdx] = {
        ...ex,
        caption_block_id: ex.caption_block_id ?? cap.id,
        text: ex.text && ex.text !== "[Figure]" ? ex.text : cap.text.trim(),
        spans: [
          {
            page: pg,
            bbox: {
              x0: Math.min(eb.x0, anchored.x0),
              y0: Math.min(eb.y0, anchored.y0),
              x1: Math.max(eb.x1, anchored.x1),
              y1: Math.max(eb.y1, anchored.y1),
            },
          },
        ],
      };
    } else {
      mergedFigs.push({
        id: `synth-fig-${cap.id}`,
        type: "figure",
        order: Math.max(0, cap.order - 0.5),
        spans: [{ page: pg, bbox: anchored }],
        text: cap.text.trim(),
        caption_block_id: cap.id,
        lang: cap.lang,
        source_parser: cap.source_parser,
      });
    }
  }

  const enrichedNonFigs = nonFigs.map((b) => {
    if (b.type === "table") {
      if (b.caption_block_id) {
        const cap = captionById.get(b.caption_block_id);
        if (cap) return { ...b, text: cap.text.trim() };
      }
      const sp = b.spans[0];
      if (sp) {
        const dim = pageDims.get(sp.page) ?? { width: 595, height: 842 };
        const mid = dim.width / 2;
        const isSingleCol = detectSingleColPage(blocksByPg.get(sp.page) ?? [], dim.width);
        const cap = strictTabCaps.find((c) => {
          const csp = c.spans[0];
          if (!csp || csp.page !== sp.page) return false;
          const dy = sp.bbox.y0 - csp.bbox.y1;
          return dy >= -4 && dy <= 45 && sameColumnOrSpan(sp.bbox, csp.bbox, mid, isSingleCol);
        });
        if (cap) return { ...b, caption_block_id: cap.id, text: cap.text.trim() };
      }
    }
    return b;
  });

  // Synthesize table boxes for booktabs/borderless tables (e.g. IEEE TABLE III) missed by find_tables()
  const synthTables: ParsedBlock[] = [];
  const existingTables = enrichedNonFigs.filter((b) => b.type === "table" && b.spans.length > 0);
  for (const cap of strictTabCaps) {
    const pg = cap.spans[0].page;
    const cb = cap.spans[0].bbox;
    const dim = pageDims.get(pg) ?? { width: 595, height: 842 };
    const mid = dim.width / 2;
    const pgBlocks = blocksByPg.get(pg) ?? [];
    const isSingleCol = detectSingleColPage(pgBlocks, dim.width);
    const alreadyCovered = existingTables.some((t) => {
      const tb = t.spans[0];
      if (tb.page !== pg) return false;
      const dy = tb.bbox.y0 - cb.y1;
      return (
        t.caption_block_id === cap.id ||
        (dy >= -4 && dy <= 45 && sameColumnOrSpan(tb.bbox, cb, mid, isSingleCol))
      );
    });
    if (alreadyCovered) continue;
    const tbox = computeCaptionAnchoredTableBox(cap, pgBlocks, dim.width, dim.height, romanPaper);
    if (!tbox) continue;
    synthTables.push({
      id: `synth-tab-${cap.id}`,
      type: "table",
      order: cap.order + 0.5,
      spans: [{ page: pg, bbox: tbox }],
      text: cap.text.trim(),
      caption_block_id: cap.id,
      lang: cap.lang,
      source_parser: cap.source_parser,
    });
  }

  return [...enrichedNonFigs, ...mergedFigs, ...synthTables].sort((a, b) => a.order - b.order);
}

interface ReaderLocationState {
  highlightCitation?: CitationItem;
  fromChat?: boolean;
  fromSessionId?: string | null;
  fromNotes?: boolean;
  fromNoteId?: string | null;
}

export function ReaderPage() {
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const locState = location.state as ReaderLocationState | null;
  const [currentPage, setCurrentPage] = useState(0);
  const [zoom, setZoom] = useState(1.0);
  const [showToc, setShowToc] = useState(true);
  const [leftTab, setLeftTab] = useState<LeftTab>("outline");
  const [showLayoutBoxes, setShowLayoutBoxes] = useState(false);
  const [rightTab, setRightTab] = useState<RightTab>("qa");
  const [activeBlockId, setActiveBlockId] = useState<string | null>(null);
  const [highlights, setHighlights] = useState<HighlightBox[]>([]);
  const [showEditModal, setShowEditModal] = useState(false);
  const [returnJump, setReturnJump] = useState<{ scrollTop: number; page: number } | null>(null);
  const [pendingQaPrompt, setPendingQaPrompt] = useState<PendingQaPrompt | null>(null);
  const tocSidebar = useResizableWidth({
    storageKey: "paperlens.reader.tocWidth",
    defaultWidth: 240,
    minWidth: 190,
    maxWidth: 420,
    side: "left",
  });
  const workbenchSidebar = useResizableWidth({
    storageKey: "paperlens.reader.workbenchWidth",
    defaultWidth: 416,
    minWidth: 340,
    maxWidth: 680,
    side: "right",
  });

  const queryClient = useQueryClient();
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const pageRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const appliedInitialCitationRef = useRef<string | null>(null);

  const { data: paper, isLoading: loadingPaper } = useQuery({
    queryKey: ["paper", id],
    queryFn: () => api.getPaper(id!),
    enabled: Boolean(id),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && ["queued", "parsing", "indexing"].includes(status) ? 2000 : false;
    },
  });

  const { data: parsed, isLoading: loadingParsed } = useQuery({
    queryKey: ["paper-parsed", id],
    queryFn: () => api.getParsedDocument(id!),
    enabled: Boolean(id) && paper?.status === "ready",
    retry: false,
  });

  const reparseMut = useMutation({
    mutationFn: () => api.reparsePaper(id!, "standard"),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["paper", id] });
      void queryClient.invalidateQueries({ queryKey: ["paper-parsed", id] });
    },
  });

  const isV3Layout = Boolean(parsed?.parser_version?.startsWith("3."));

  const pagesList = useMemo(() => {
    if (parsed?.pages?.length) {
      return [...parsed.pages].sort((a, b) => a.index - b.index);
    }
    const count = Math.max(1, paper?.page_count ?? 1);
    return Array.from({ length: count }, (_, idx) => ({
      index: idx,
      width: 595,
      height: 842,
      image_path: "",
      is_ocr: false,
      columns_detected: 1,
    }));
  }, [parsed?.pages, paper?.page_count]);

  const totalPages = pagesList.length;

  const consolidatedBlocks = useMemo(
    () => consolidateFigureBlocks(parsed?.blocks ?? [], pagesList, isV3Layout),
    [parsed?.blocks, pagesList, isV3Layout]
  );

  const blocksByPage = useMemo(() => {
    const map: Record<number, ParsedBlock[]> = {};
    for (const blk of consolidatedBlocks) {
      const seen = new Set<number>();
      for (const sp of blk.spans) {
        if (!seen.has(sp.page)) {
          seen.add(sp.page);
          (map[sp.page] ??= []).push(blk);
        }
      }
    }
    return map;
  }, [consolidatedBlocks]);

  const scrollToLocation = useCallback(
    (pageIndex: number, yRatio = 0, behavior: ScrollBehavior = "smooth") => {
      const clampedPage = Math.max(0, Math.min(totalPages - 1, pageIndex));
      setCurrentPage(clampedPage);
      const container = scrollContainerRef.current;
      const pageEl = pageRefs.current[clampedPage];
      if (!container || !pageEl) return;

      const containerRect = container.getBoundingClientRect();
      const pageRect = pageEl.getBoundingClientRect();
      const pageTopInContainer = pageRect.top - containerRect.top + container.scrollTop;
      const clampedRatio = Math.max(0, Math.min(1, yRatio));
      const targetOffset =
        clampedRatio > 0
          ? pageTopInContainer + pageEl.clientHeight * clampedRatio - container.clientHeight * 0.28
          : pageTopInContainer - 16;

      container.scrollTo({
        top: Math.max(0, targetOffset),
        behavior,
      });
    },
    [totalPages]
  );

  // Sync currentPage indicator while user scrolls continuously
  const handleViewportScroll = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    const containerRect = container.getBoundingClientRect();
    const anchorY = containerRect.top + container.clientHeight * 0.3;

    let bestPage = 0;
    let bestDist = Infinity;
    for (let i = 0; i < totalPages; i++) {
      const el = pageRefs.current[i];
      if (!el) continue;
      const rect = el.getBoundingClientRect();
      if (rect.top <= anchorY && rect.bottom >= anchorY) {
        bestPage = i;
        break;
      }
      const dist = Math.min(Math.abs(rect.top - anchorY), Math.abs(rect.bottom - anchorY));
      if (dist < bestDist) {
        bestDist = dist;
        bestPage = i;
      }
    }
    setCurrentPage(bestPage);
  }, [totalPages]);

  // Keyboard navigation j/k (specs/08 §5)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (e.key === "j") scrollToLocation(Math.min(totalPages - 1, currentPage + 1));
      if (e.key === "k") scrollToLocation(Math.max(0, currentPage - 1));
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [currentPage, totalPages, scrollToLocation]);

  const headings = useMemo(() => {
    if (!parsed) return [];
    if (isV3Layout) {
      const v3Raw = consolidatedBlocks
        .filter((b) => b.type === "heading" && b.order >= 0 && b.text.trim().length > 0)
        .sort((a, b) => a.order - b.order);
      const deduped: ParsedBlock[] = [];
      let lastNorm = "";
      for (const h of v3Raw) {
        const norm = h.text.trim().replace(/\s+/g, " ").toLowerCase();
        if (norm === lastNorm) continue;
        lastNorm = norm;
        deduped.push(h);
      }
      return deduped;
    }
    const pageHeights = new Map(pagesList.map((p) => [p.index, p.height]));
    const mediaBoxesByPage = new Map<number, { x0: number; y0: number; x1: number; y1: number }[]>();
    const figCapsByPage = new Map<number, { x0: number; y0: number; x1: number; y1: number }[]>();

    for (const b of consolidatedBlocks) {
      if (b.order < 0 || !b.spans.length) continue;
      const sp = b.spans[0];
      if (b.type === "figure" || b.type === "table") {
        const arr = mediaBoxesByPage.get(sp.page) ?? [];
        arr.push(sp.bbox);
        mediaBoxesByPage.set(sp.page, arr);
      } else if (b.type === "figure_caption" && STRICT_FIG_CAP_RE.test(b.text.trim())) {
        const arr = figCapsByPage.get(sp.page) ?? [];
        arr.push(sp.bbox);
        figCapsByPage.set(sp.page, arr);
      }
    }

    const isInsideMediaOrHeader = (b: ParsedBlock): boolean => {
      const sp = b.spans[0];
      if (!sp) return false;
      const ph = pageHeights.get(sp.page) ?? 842;
      if (sp.bbox.y1 <= ph * 0.085) return true;
      const mboxes = mediaBoxesByPage.get(sp.page) ?? [];
      if (mboxes.some((mb) => boxesOverlapOrNear(sp.bbox, mb, 4, 4))) return true;
      const width = sp.bbox.x1 - sp.bbox.x0;
      if (width <= 180) {
        const caps = figCapsByPage.get(sp.page) ?? [];
        if (
          caps.some(
            (c) =>
              c.y0 - sp.bbox.y1 > 0 &&
              c.y0 - sp.bbox.y1 <= 200 &&
              Math.min(sp.bbox.x1, c.x1) - Math.max(sp.bbox.x0, c.x0) > 0
          )
        ) {
          return true;
        }
      }
      return false;
    };

    const raw = consolidatedBlocks
      .filter((b) => b.type === "heading" && b.order >= 0 && !isInsideMediaOrHeader(b))
      .sort((a, b) => a.order - b.order);

    const romanCount = raw.filter((b) => OUTLINE_ROMAN_L1_RE.test(b.text.trim())).length;
    const romanPaper = romanCount >= 2;

    const structured = raw
      .map((b) => ({ block: b, inferredLevel: inferOutlineLevel(b.text, romanPaper) }))
      .filter((item) => item.inferredLevel !== null);
    const useStructured = structured.length >= 2;
    const source: ParsedBlock[] = useStructured
      ? structured.map((item) => ({
          ...item.block,
          heading_level: item.inferredLevel ?? item.block.heading_level ?? 1,
        }))
      : raw.filter((b) => isValidOutlineText(b.text));

    // Recover section headings merged by PyMuPDF into the start/end of adjacent paragraphs
    if (!romanPaper) {
      const existingNorms = new Set(
        source.map((h) => h.text.trim().replace(/\s+/g, " ").toLowerCase())
      );
      const recovered: ParsedBlock[] = [];
      const trailingRe =
        /(?:[.?!)\]]|\b\d{4,}|\d{4,}\/[\w.-]+)\s+((?:[1-9]|1\d|20)(?:\.(?:[1-9]|1\d|20))?\s+[A-Z][A-Za-z0-9\-/()&]*(?:\s+(?:[A-Z][A-Za-z0-9\-/()&]*|and|of|the|for|in|on|to|with|via|by|its|a|an)){0,6})$/;
      const leadingSubRe =
        /^((?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\s+[A-Z][A-Za-z0-9\-/()&]*(?:\s+(?:[A-Z][A-Za-z0-9\-/()&]*|algorithm|and|of|the|for|in|on|to|with|via|by|its|a|an)){1,6})(?=\s+(?:[a-z]|[\u{1d400}-\u{1d7ff}]))/u;
      const midStdRe =
        /(?:^|[.?!)\]]\s+)((?:[1-9]|1\d|20)\s+(?:Introduction|Background|Preliminar(?:y|ies)|Related\s+Work|Motivation|Proposed\s+Method|Method(?:ology)?|Approach|Experiments?|Evaluation|Results?|Discussion|Conclusions?))(?=\s|$)/g;

      const pushRecovered = (b: ParsedBlock, title: string, orderOffset: number, atBottom: boolean) => {
        const lvl = inferOutlineLevel(title, false);
        if (lvl === null) return;
        const norm = title.trim().replace(/\s+/g, " ").toLowerCase();
        if (existingNorms.has(norm)) return;
        existingNorms.add(norm);
        const sp = b.spans[0];
        const bb = sp.bbox;
        const y0 = atBottom ? Math.max(bb.y0, bb.y1 - 16) : bb.y0;
        const y1 = atBottom ? bb.y1 : Math.min(bb.y1, bb.y0 + 16);
        recovered.push({
          ...b,
          id: `rec-h-${b.id}-${orderOffset}`,
          type: "heading",
          heading_level: lvl,
          order: b.order + orderOffset,
          text: title.trim(),
          spans: [{ page: sp.page, bbox: { x0: bb.x0, y0, x1: bb.x1, y1 } }],
        });
      };

      for (const b of consolidatedBlocks) {
        if (b.type !== "paragraph" || b.order < 0 || !b.spans.length || isInsideMediaOrHeader(b)) {
          continue;
        }
        const txt = b.text.trim();
        const lm = leadingSubRe.exec(txt);
        if (lm?.[1]) {
          pushRecovered(b, lm[1], -0.2, false);
        }
        let mm: RegExpExecArray | null;
        midStdRe.lastIndex = 0;
        while ((mm = midStdRe.exec(txt)) !== null) {
          if (mm[1]) {
            pushRecovered(b, mm[1], 0.1, mm.index > txt.length * 0.5);
          }
        }
        const tm = trailingRe.exec(txt);
        if (tm?.[1]) {
          pushRecovered(b, tm[1], 0.4, true);
        }
      }
      if (recovered.length > 0) {
        const parseSecTuple = (txt: string): number[] | null => {
          const m = /^(\d+(?:\.\d+){0,2})\.?\s+/.exec(txt.trim());
          return m ? m[1].split(".").map((n) => parseInt(n, 10)) : null;
        };
        source.push(...recovered);
        source.sort((a, b) => {
          const pa = a.spans[0]?.page ?? 0;
          const pb = b.spans[0]?.page ?? 0;
          if (pa !== pb) return pa - pb;
          const ta = parseSecTuple(a.text);
          const tb = parseSecTuple(b.text);
          if (ta && tb) {
            const len = Math.max(ta.length, tb.length);
            for (let i = 0; i < len; i++) {
              const va = ta[i] ?? -1;
              const vb = tb[i] ?? -1;
              if (va !== vb) return va - vb;
            }
          }
          return a.order - b.order;
        });
      }
    }

    const deduped: ParsedBlock[] = [];
    let lastNorm = "";
    for (const h of source) {
      const norm = h.text.trim().replace(/\s+/g, " ").toLowerCase();
      if (norm === lastNorm) continue;
      lastNorm = norm;
      deduped.push(h);
    }
    return deduped;
  }, [parsed, consolidatedBlocks, pagesList, isV3Layout]);

  const mediaBlocks = useMemo(() => {
    if (!parsed) return [];
    return consolidatedBlocks
      .filter((b) => (b.type === "figure" || b.type === "table") && b.order >= 0)
      .sort((a, b) => a.order - b.order);
  }, [parsed, consolidatedBlocks]);

  const parseStats = useMemo(() => {
    const blocks = consolidatedBlocks;
    let tables = 0;
    let figures = 0;
    let equations = 0;
    let refs = 0;
    for (const b of blocks) {
      if (b.type === "table") tables++;
      else if (b.type === "figure") figures++;
      else if (b.type === "equation") equations++;
      else if (b.type === "reference_item") refs++;
    }
    return {
      totalBlocks: blocks.length,
      tables,
      figures,
      equations,
      refs,
    };
  }, [consolidatedBlocks]);

  const activeHeadingId = useMemo(() => {
    if (headings.length === 0) return null;
    if (activeBlockId && headings.some((h) => h.id === activeBlockId)) {
      return activeBlockId;
    }
    const onCurrent = headings.find((h) => (h.spans[0]?.page ?? 0) === currentPage);
    if (onCurrent) return onCurrent.id;
    let lastBefore: ParsedBlock | null = null;
    for (const h of headings) {
      if ((h.spans[0]?.page ?? 0) <= currentPage) lastBefore = h;
      else break;
    }
    return lastBefore?.id ?? headings[0].id;
  }, [headings, activeBlockId, currentPage]);

  const recordReturnPoint = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    setReturnJump({ scrollTop: container.scrollTop, page: currentPage });
  }, [currentPage]);

  const handleReturnJump = useCallback(() => {
    if (!returnJump) return;
    const container = scrollContainerRef.current;
    if (container) {
      container.scrollTo({ top: returnJump.scrollTop, behavior: "smooth" });
    }
    setCurrentPage(returnJump.page);
    setReturnJump(null);
  }, [returnJump]);

  const locateBlock = useCallback(
    (blk: ParsedBlock) => {
      const sp = blk.spans[0];
      if (!sp) return;
      recordReturnPoint();
      const pageMeta = pagesList[sp.page];
      const yRatio = pageMeta ? sp.bbox.y0 / Math.max(1, pageMeta.height) : 0;
      setActiveBlockId(blk.id);
      setHighlights([
        {
          page: sp.page,
          x0: sp.bbox.x0,
          y0: sp.bbox.y0,
          x1: sp.bbox.x1,
          y1: sp.bbox.y1,
          key: `${blk.id}-${Date.now()}`,
        },
      ]);
      scrollToLocation(sp.page, yRatio);
    },
    [pagesList, recordReturnPoint, scrollToLocation]
  );

  const locateCitation = useCallback(
    (cit: CitationItem) => {
      recordReturnPoint();
      const spans = cit.highlights ?? [];
      if (spans.length === 0) {
        scrollToLocation(cit.page_start ?? 0, 0);
        return;
      }
      const first = spans[0];
      const pageMeta = pagesList[first.page];
      const yRatio = pageMeta ? first.bbox.y0 / Math.max(1, pageMeta.height) : 0;
      const ts = Date.now();
      setHighlights(
        spans.map((sp, i) => ({
          page: sp.page,
          x0: sp.bbox.x0,
          y0: sp.bbox.y0,
          x1: sp.bbox.x1,
          y1: sp.bbox.y1,
          key: `cit-${cit.id}-${i}-${ts}`,
        }))
      );
      scrollToLocation(first.page, yRatio);
    },
    [pagesList, recordReturnPoint, scrollToLocation]
  );

  const handleExplainBlock = useCallback(
    (blk: ParsedBlock) => {
      locateBlock(blk);
      const pageNo = (blk.spans[0]?.page ?? 0) + 1;
      const snippet = (blk.latex || blk.text || "").trim().slice(0, 600);
      if (!snippet) return;
      setRightTab("qa");
      setPendingQaPrompt({
        id: `explain-${blk.id}-${Date.now()}`,
        content: `请结合第 ${pageNo} 页的这段原文（${blk.type}），按「概念/公式 5 步讲人话」拆解它的含义与作用：\n\n${snippet}`,
        methodologyId: "builtin:concept_plain",
        mode: "fast",
      });
    },
    [locateBlock]
  );

  const handleCiteBlock = useCallback(
    (blk: ParsedBlock) => {
      locateBlock(blk);
      const pageNo = (blk.spans[0]?.page ?? 0) + 1;
      const kindLabel = blk.type === "figure" ? "配图" : "表格";
      const snippet = (blk.text || "").trim().slice(0, 500);
      setRightTab("qa");
      setPendingQaPrompt({
        id: `cite-${blk.id}-${Date.now()}`,
        content: `请结合第 ${pageNo} 页的${kindLabel}${snippet && snippet !== "[Figure]" ? `（${snippet}）` : ""}，帮我解读它传达的核心结论、关键数据对比，以及可能存在的实验或展示局限：`,
        mode: "auto",
      });
    },
    [locateBlock]
  );

  // If navigated from ChatPage with a target citation, jump and highlight once ready
  useEffect(() => {
    const state = location.state as ReaderLocationState | null;
    const cit = state?.highlightCitation;
    if (!cit || paper?.status !== "ready" || !parsed) return;
    const token = `${paper.id}:${cit.chunk_id}:${cit.id}`;
    if (appliedInitialCitationRef.current === token) return;
    appliedInitialCitationRef.current = token;
    const spans = cit.highlights ?? [];
    const targetPage = spans.length > 0 ? spans[0].page : (cit.page_start ?? 0);
    const pageMeta = pagesList[targetPage];
    const yRatio =
      spans.length > 0 && pageMeta ? spans[0].bbox.y0 / Math.max(1, pageMeta.height) : 0;
    const ts = Date.now();
    if (spans.length > 0) {
      setHighlights(
        spans.map((sp, i) => ({
          page: sp.page,
          x0: sp.bbox.x0,
          y0: sp.bbox.y0,
          x1: sp.bbox.x1,
          y1: sp.bbox.y1,
          key: `cit-${cit.id}-${i}-${ts}`,
        }))
      );
    }
    const timer = window.setTimeout(() => {
      scrollToLocation(targetPage, yRatio, "auto");
    }, 80);
    return () => window.clearTimeout(timer);
  }, [location.state, paper?.id, paper?.status, parsed, pagesList, scrollToLocation]);

  if (loadingPaper) {
    return <div className="p-8 text-sm text-ink-2">正在打开论文…</div>;
  }
  if (!paper) {
    return (
      <div className="p-8 text-sm text-unsupported">
        未找到该论文。
        <Link to="/library" className="text-accent underline ml-2">
          返回文献库
        </Link>
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col bg-paper">
      {/* Top bar (specs/08 §3) */}
      <header className="h-14 px-5 border-b border-rule/90 bg-sheet shadow-[0_1px_4px_rgba(15,23,42,0.03)] flex items-center justify-between gap-4 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          {locState?.fromChat ? (
            <>
              <button
                type="button"
                onClick={() =>
                  navigate("/chat", {
                    state: { sessionId: locState.fromSessionId ?? undefined },
                  })
                }
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-accent/25 bg-accent-soft text-xs font-medium text-accent hover:bg-accent-soft-hover transition-colors shrink-0"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>返回对话</span>
              </button>
              <Link
                to="/library"
                className="text-xs text-ink-2 hover:text-ink shrink-0"
              >
                文献库
              </Link>
            </>
          ) : locState?.fromNotes ? (
            <>
              <button
                type="button"
                onClick={() =>
                  navigate("/notes", {
                    state: { noteId: locState.fromNoteId ?? undefined },
                  })
                }
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-accent/25 bg-accent-soft text-xs font-medium text-accent hover:bg-accent-soft-hover transition-colors shrink-0"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>返回笔记</span>
              </button>
              <Link
                to="/library"
                className="text-xs text-ink-2 hover:text-ink shrink-0"
              >
                文献库
              </Link>
            </>
          ) : (
            <Link
              to="/library"
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs text-ink-2 hover:text-ink hover:bg-paper transition-colors shrink-0"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>文献库</span>
            </Link>
          )}
          <span className="text-rule">/</span>
          <h1 className="text-sm font-semibold tracking-tight text-ink truncate">
            {paper.title || paper.filename}
          </h1>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {paper.quality_score !== null && paper.quality_score !== undefined && (
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                paper.quality_score < 60
                  ? "border-amber-200 bg-amber-50 text-partial"
                  : "border-emerald-200 bg-emerald-50 text-emerald-700"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  paper.quality_score < 60 ? "bg-amber-500" : "bg-emerald-500"
                }`}
              />
              <span>质量 {Math.round(paper.quality_score)}</span>
            </span>
          )}
          <button
            type="button"
            onClick={() => setShowEditModal(true)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-rule bg-sheet text-xs font-medium text-ink-2 hover:text-ink hover:bg-paper transition-colors"
            title="编辑标题、作者、年份与会议信息"
          >
            <Pencil className="w-3.5 h-3.5" />
            <span>编辑信息</span>
          </button>
          <button
            type="button"
            onClick={() => setShowToc((v) => !v)}
            className="p-1.5 rounded-lg border border-rule bg-sheet text-ink-2 hover:text-ink hover:bg-paper transition-colors"
            title={showToc ? "收起目录" : "展开目录"}
          >
            {showToc ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
          </button>
        </div>
      </header>

      {/* Three-column workspace */}
      <div className="flex-1 min-h-0 flex">
        {/* Left TOC & Structure sidebar */}
        {showToc && (
          <>
            <aside
              style={{ width: tocSidebar.width }}
              className="border-r border-rule/90 bg-[#f8fafc] flex flex-col shrink-0 hidden lg:flex"
            >
            <div className="p-3 pb-2 shrink-0">
              <div className="text-[11px] font-semibold tracking-wide text-ink-2 mb-2.5 px-1">
                章节大纲与解析结构
              </div>
              <div className="grid grid-cols-2 gap-1 p-0.5 rounded-lg bg-slate-200/60">
                <button
                  type="button"
                  onClick={() => setLeftTab("outline")}
                  className={`py-1 rounded-md text-[11px] transition-all whitespace-nowrap ${
                    leftTab === "outline"
                      ? "bg-sheet text-ink font-semibold shadow-sm"
                      : "text-ink-2 hover:text-ink"
                  }`}
                >
                  大纲 ({headings.length})
                </button>
                <button
                  type="button"
                  onClick={() => setLeftTab("media")}
                  className={`py-1 rounded-md text-[11px] transition-all whitespace-nowrap ${
                    leftTab === "media"
                      ? "bg-sheet text-ink font-semibold shadow-sm"
                      : "text-ink-2 hover:text-ink"
                  }`}
                >
                  图表 ({mediaBlocks.length})
                </button>
              </div>
            </div>

            <div className="flex-1 min-h-0 overflow-y-auto px-2.5 py-1">
              {leftTab === "outline" ? (
                headings.length === 0 ? (
                  <p className="text-xs text-ink-2 px-2 py-4">未检测到章节标题</p>
                ) : (
                  <ul className="space-y-0.5">
                    {headings.map((h) => {
                      const active = h.id === activeHeadingId;
                      const indent = Math.max(0, Math.min(2, (h.heading_level ?? 1) - 1) * 12);
                      return (
                        <li key={h.id}>
                          <button
                            type="button"
                            onClick={() => locateBlock(h)}
                            title={h.text}
                            style={{ paddingLeft: `${10 + indent}px` }}
                            className={`w-full text-left py-1.5 pr-2.5 rounded-md text-xs truncate transition-all border-l-[3px] ${
                              active
                                ? "border-accent bg-accent-soft text-accent font-semibold"
                                : "border-transparent text-slate-600 hover:bg-slate-200/50 hover:text-ink"
                            }`}
                          >
                            {h.text}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )
              ) : mediaBlocks.length === 0 ? (
                <p className="text-xs text-ink-2 px-2 py-4">暂未识别到图表块</p>
              ) : (
                <ul className="space-y-1">
                  {mediaBlocks.map((m, idx) => {
                    const isFig = m.type === "figure";
                    const pageNo = (m.spans[0]?.page ?? 0) + 1;
                    const active = activeBlockId === m.id;
                    const label =
                      m.text && m.text !== "[Figure]"
                        ? m.text
                        : `${isFig ? "Figure" : "Table"} ${idx + 1}`;
                    return (
                      <li key={m.id}>
                        <button
                          type="button"
                          onClick={() => locateBlock(m)}
                          className={`w-full text-left px-2 py-1.5 rounded-lg border text-xs transition-all flex items-start gap-2 ${
                            active
                              ? "border-accent/40 bg-accent-soft text-accent"
                              : "border-transparent hover:border-rule hover:bg-sheet text-slate-700"
                          }`}
                        >
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold shrink-0 ${
                              isFig
                                ? "bg-violet-100 text-violet-700"
                                : "bg-amber-100 text-amber-700"
                            }`}
                          >
                            {isFig ? "图" : "表"}
                          </span>
                          <div className="min-w-0 flex-1">
                            <div className="truncate font-medium">{label}</div>
                            <div className="text-[10px] text-ink-2">第 {pageNo} 页</div>
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* Parse quality summary card */}
            {parsed && (
              <div className="p-3 pt-2 shrink-0 border-t border-rule/70">
                <div className="rounded-xl border border-rule bg-sheet p-2.5 text-[11px] space-y-1.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
                  <div className="flex items-center justify-between font-semibold text-ink">
                    <span>解析自检</span>
                    <button
                      type="button"
                      disabled={reparseMut.isPending}
                      onClick={() => reparseMut.mutate()}
                      title="使用最新 v3.0 版面引擎重新解析此论文"
                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium border transition-colors ${
                        isV3Layout
                          ? "border-rule text-ink-2 hover:text-ink hover:bg-paper"
                          : "border-accent/40 bg-accent-soft text-accent hover:bg-accent-soft-hover"
                      }`}
                    >
                      <RefreshCw className={`w-2.5 h-2.5 ${reparseMut.isPending ? "animate-spin" : ""}`} />
                      <span>{reparseMut.isPending ? "解析中…" : isV3Layout ? "重解析" : "升级 v3.0"}</span>
                    </button>
                  </div>
                  <div className="flex items-center justify-between text-ink-2">
                    <span>页数 / 文本块</span>
                    <span className="font-medium text-ink tabular-nums">
                      {totalPages} 页 · {parseStats.totalBlocks} 块
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-ink-2">
                    <span>表格 / 图片 / 公式</span>
                    <span className="font-medium text-ink tabular-nums">
                      {parseStats.tables} · {parseStats.figures} · {parseStats.equations}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-ink-2">
                    <span>参考文献分块</span>
                    <span
                      className={`font-medium ${
                        parseStats.refs > 0 ? "text-emerald-600" : "text-ink-2"
                      }`}
                    >
                      {parseStats.refs > 0 ? `✓ ${parseStats.refs} 条` : "未检出"}
                    </span>
                  </div>
                </div>
              </div>
            )}
            </aside>
            <ResizeHandle
              onMouseDown={tocSidebar.onMouseDown}
              onDoubleClick={tocSidebar.onDoubleClick}
              isDragging={tocSidebar.isDragging}
              className="hidden lg:flex"
              label="拖动调整目录侧边栏宽度（双击恢复默认）"
            />
          </>
        )}

        {/* Center continuous vertical PDF viewport */}
        <section className="relative flex-1 min-w-0 flex flex-col bg-[#f1f0ec]">
          <div
            ref={scrollContainerRef}
            onScroll={handleViewportScroll}
            className="flex-1 overflow-auto px-6 pt-6 pb-20"
          >
            {paper.status !== "ready" ? (
              <div className="h-full flex items-center justify-center text-sm text-ink-2">
                当前论文状态：{paper.status_detail || paper.status}（{paper.progress}%）
              </div>
            ) : (
              <div className="space-y-4">
                {pagesList.map((pg) => (
                  <div
                    key={pg.index}
                    ref={(el) => {
                      pageRefs.current[pg.index] = el;
                    }}
                  >
                    <PdfPageCanvas
                      paperId={paper.id}
                      pageIndex={pg.index}
                      pageWidth={pg.width}
                      pageHeight={pg.height}
                      zoom={zoom}
                      showLayoutBoxes={showLayoutBoxes}
                      blocks={blocksByPage[pg.index] ?? []}
                      activeBlockId={activeBlockId}
                      highlights={highlights}
                      eager={pg.index <= 1}
                      onSelectBlock={(blk) => {
                        setActiveBlockId(blk.id);
                        setRightTab("parsed");
                      }}
                    />
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Floating Glassmorphic PDF Pill Toolbar */}
          <div className="pointer-events-none absolute bottom-4 inset-x-0 flex justify-center px-4 z-20">
            <div className="pointer-events-auto saas-glass border border-rule/90 shadow-elevated rounded-full px-4 py-1.5 flex items-center gap-3 text-xs text-ink-2">
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={currentPage <= 0}
                  onClick={() => scrollToLocation(Math.max(0, currentPage - 1))}
                  className="p-1.5 rounded-full hover:bg-paper text-ink disabled:opacity-30 transition-colors"
                  aria-label="上一页"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <span className="tabular-nums font-medium text-ink px-1">
                  {currentPage + 1} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={currentPage >= totalPages - 1}
                  onClick={() => scrollToLocation(Math.min(totalPages - 1, currentPage + 1))}
                  className="p-1.5 rounded-full hover:bg-paper text-ink disabled:opacity-30 transition-colors"
                  aria-label="下一页"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>

              <span className="h-3.5 w-px bg-rule" />

              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.15).toFixed(2)))}
                  className="p-1.5 rounded-full hover:bg-paper text-ink transition-colors"
                  aria-label="缩小"
                >
                  <ZoomOut className="w-3.5 h-3.5" />
                </button>
                <span className="w-10 text-center tabular-nums font-medium text-ink">
                  {Math.round(zoom * 100)}%
                </span>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(1.8, +(z + 0.15).toFixed(2)))}
                  className="p-1.5 rounded-full hover:bg-paper text-ink transition-colors"
                  aria-label="放大"
                >
                  <ZoomIn className="w-3.5 h-3.5" />
                </button>
              </div>

              <span className="h-3.5 w-px bg-rule" />

              <button
                type="button"
                onClick={() => setShowLayoutBoxes((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full transition-colors ${
                  showLayoutBoxes
                    ? "bg-accent-soft text-accent font-semibold"
                    : "text-ink-2 hover:text-ink hover:bg-paper"
                }`}
              >
                <Layers className="w-3.5 h-3.5" />
                <span>版面框</span>
              </button>

              {returnJump && (
                <>
                  <span className="h-3.5 w-px bg-rule" />
                  <button
                    type="button"
                    onClick={handleReturnJump}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-accent text-white font-medium hover:bg-accent-hover transition-colors"
                  >
                    <Undo2 className="w-3.5 h-3.5" />
                    <span>返回第 {returnJump.page + 1} 页</span>
                  </button>
                </>
              )}
            </div>
          </div>
        </section>

        <ResizeHandle
          onMouseDown={workbenchSidebar.onMouseDown}
          onDoubleClick={workbenchSidebar.onDoubleClick}
          isDragging={workbenchSidebar.isDragging}
          label="拖动调整右侧工作区宽度（双击恢复默认）"
        />

        {/* Right workbench panel */}
        <aside
          style={{ width: workbenchSidebar.width }}
          className="border-l border-rule/90 bg-sheet flex flex-col shrink-0"
        >
          <div className="px-3 py-2 border-b border-rule/80 shrink-0">
            <div className="grid grid-cols-4 gap-1 p-1 rounded-lg bg-paper border border-rule/60">
              {(
                [
                  ["qa", "问答"],
                  ["card", "速读卡"],
                  ["parsed", "解析"],
                  ["notes", "笔记"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setRightTab(key)}
                  className={`py-1.5 rounded-md text-xs transition-all ${
                    rightTab === key
                      ? "bg-sheet text-accent font-semibold shadow-sm"
                      : "text-ink-2 hover:text-ink"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto">
            {rightTab === "qa" ? (
              <QaPanel
                paperId={paper.id}
                paperTitle={paper.title || paper.filename}
                onLocateCitation={locateCitation}
                onOpenNotes={() => setRightTab("notes")}
                pendingPrompt={pendingQaPrompt}
                onConsumedPendingPrompt={() => setPendingQaPrompt(null)}
              />
            ) : rightTab === "parsed" ? (
              loadingParsed ? (
                <div className="p-4 text-xs text-ink-2">正在加载结构化解析结果…</div>
              ) : parsed ? (
                <ParsedPanel
                  paperId={paper.id}
                  paperTitle={paper.title || paper.filename}
                  parsed={{
                    ...parsed,
                    blocks: consolidatedBlocks.filter(
                      (b) => !b.id.startsWith("synth-fig-") && !b.id.startsWith("synth-tab-")
                    ),
                  }}
                  activeBlockId={activeBlockId}
                  onLocateBlock={locateBlock}
                  onExplainBlock={handleExplainBlock}
                  onCiteBlock={handleCiteBlock}
                />
              ) : (
                <div className="p-4 text-xs text-ink-2">暂无解析结果。</div>
              )
            ) : rightTab === "card" ? (
              <PaperCardPanel paperId={paper.id} />
            ) : (
              <PaperNotesPanel
                paperId={paper.id}
                currentPage={currentPage}
                onLocateCitation={locateCitation}
              />
            )}
          </div>
        </aside>
      </div>
      {showEditModal && (
        <EditPaperModal paper={paper} onClose={() => setShowEditModal(false)} />
      )}
    </div>
  );
}
