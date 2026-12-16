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
import { PaperNotesPanel } from "@/components/PaperNotesPanel";
import { ResizeHandle, useResizableWidth } from "@/components/ResizableHandle";

type RightTab = "qa" | "parsed" | "notes";
type LeftTab = "outline" | "media";

function attachCaptionLabels(blocks: ParsedBlock[]): ParsedBlock[] {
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
    () => attachCaptionLabels(parsed?.blocks ?? []),
    [parsed?.blocks]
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
    const raw = consolidatedBlocks
      .filter((b) => b.type === "heading" && b.order >= 0 && b.text.trim().length > 0)
      .sort((a, b) => a.order - b.order);
    const deduped: ParsedBlock[] = [];
    let lastNorm = "";
    for (const h of raw) {
      const norm = h.text.trim().replace(/\s+/g, " ").toLowerCase();
      if (norm === lastNorm) continue;
      lastNorm = norm;
      deduped.push(h);
    }
    return deduped;
  }, [parsed, consolidatedBlocks]);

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
            <div className="grid grid-cols-3 gap-1 p-1 rounded-lg bg-paper border border-rule/60">
              {(
                [
                  ["qa", "问答"],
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
                    blocks: consolidatedBlocks,
                  }}
                  activeBlockId={activeBlockId}
                  onLocateBlock={locateBlock}
                  onExplainBlock={handleExplainBlock}
                  onCiteBlock={handleCiteBlock}
                />
              ) : (
                <div className="p-4 text-xs text-ink-2">暂无解析结果。</div>
              )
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
