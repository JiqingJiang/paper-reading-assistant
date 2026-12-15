import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Layers,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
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

type RightTab = "qa" | "card" | "parsed" | "notes";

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
  const [showLayoutBoxes, setShowLayoutBoxes] = useState(false);
  const [rightTab, setRightTab] = useState<RightTab>("qa");
  const [activeBlockId, setActiveBlockId] = useState<string | null>(null);
  const [highlights, setHighlights] = useState<HighlightBox[]>([]);
  const [showEditModal, setShowEditModal] = useState(false);
  const [returnJump, setReturnJump] = useState<{ scrollTop: number; page: number } | null>(null);
  const [pendingQaPrompt, setPendingQaPrompt] = useState<PendingQaPrompt | null>(null);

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

  const blocksByPage = useMemo(() => {
    const map: Record<number, ParsedBlock[]> = {};
    for (const blk of parsed?.blocks ?? []) {
      const seen = new Set<number>();
      for (const sp of blk.spans) {
        if (!seen.has(sp.page)) {
          seen.add(sp.page);
          (map[sp.page] ??= []).push(blk);
        }
      }
    }
    return map;
  }, [parsed?.blocks]);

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
    return (parsed.blocks ?? [])
      .filter((b) => b.type === "heading" && b.order >= 0)
      .sort((a, b) => a.order - b.order);
  }, [parsed]);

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
      <header className="h-12 px-4 border-b border-rule bg-sheet flex items-center justify-between gap-4 shrink-0">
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
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[6px] border border-accent/30 bg-[#e9f1ee] text-xs font-medium text-accent hover:bg-[#dce9e4] shrink-0"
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
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[6px] border border-accent/30 bg-[#e9f1ee] text-xs font-medium text-accent hover:bg-[#dce9e4] shrink-0"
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
              className="inline-flex items-center gap-1 text-xs text-ink-2 hover:text-ink shrink-0"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>文献库</span>
            </Link>
          )}
          <span className="text-rule">/</span>
          <h1 className="text-sm font-medium text-ink truncate">
            {paper.title || paper.filename}
          </h1>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {paper.quality_score !== null && paper.quality_score !== undefined && (
            <span
              className={`px-2 py-0.5 rounded-[4px] text-xs border ${
                paper.quality_score < 60
                  ? "border-partial/40 bg-[#fdf6e7] text-partial"
                  : "border-accent/25 bg-[#e9f1ee] text-accent"
              }`}
            >
              质量 {Math.round(paper.quality_score)}
            </span>
          )}
          <button
            type="button"
            onClick={() => setShowEditModal(true)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
            title="编辑标题、作者、年份与会议信息"
          >
            <Pencil className="w-3.5 h-3.5" />
            <span>编辑信息</span>
          </button>
          <button
            type="button"
            onClick={() => setShowToc((v) => !v)}
            className="p-1.5 rounded-[6px] border border-rule text-ink-2 hover:text-ink"
            title={showToc ? "收起目录" : "展开目录"}
          >
            {showToc ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
          </button>
        </div>
      </header>

      {/* Three-column workspace */}
      <div className="flex-1 min-h-0 flex">
        {/* Left TOC sidebar */}
        {showToc && (
          <aside className="w-56 border-r border-rule bg-sheet overflow-y-auto p-3 shrink-0 hidden lg:block">
            <div className="text-xs font-medium text-ink-2 mb-2 px-2">目录</div>
            {headings.length === 0 ? (
              <p className="text-xs text-ink-2 px-2">未检测到章节标题</p>
            ) : (
              <ul className="space-y-0.5">
                {headings.map((h) => {
                  const pIdx = h.spans[0]?.page ?? 0;
                  const active = pIdx === currentPage;
                  const indent = Math.max(0, ((h.heading_level ?? 1) - 1) * 12);
                  return (
                    <li key={h.id}>
                      <button
                        type="button"
                        onClick={() => locateBlock(h)}
                        style={{ paddingLeft: `${8 + indent}px` }}
                        className={`w-full text-left py-1.5 pr-2 rounded-[6px] text-xs truncate transition-colors ${
                          active
                            ? "bg-[#e9f1ee] text-accent font-medium"
                            : "text-ink-2 hover:bg-paper hover:text-ink"
                        }`}
                      >
                        {h.text}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </aside>
        )}

        {/* Center continuous vertical PDF viewport */}
        <section className="flex-1 min-w-0 flex flex-col">
          <div
            ref={scrollContainerRef}
            onScroll={handleViewportScroll}
            className="flex-1 overflow-auto p-6"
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

          {/* Bottom PDF toolbar */}
          <div className="h-10 px-4 border-t border-rule bg-sheet flex items-center justify-center gap-4 text-xs text-ink-2 shrink-0">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={currentPage <= 0}
                onClick={() => scrollToLocation(Math.max(0, currentPage - 1))}
                className="p-1 rounded hover:bg-paper disabled:opacity-30"
                aria-label="上一页"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="tabular-nums text-ink">
                第 {currentPage + 1} / {totalPages} 页
              </span>
              <button
                type="button"
                disabled={currentPage >= totalPages - 1}
                onClick={() => scrollToLocation(Math.min(totalPages - 1, currentPage + 1))}
                className="p-1 rounded hover:bg-paper disabled:opacity-30"
                aria-label="下一页"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <span className="text-rule">|</span>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.15).toFixed(2)))}
                className="p-1 rounded hover:bg-paper"
                aria-label="缩小"
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              <span className="w-11 text-center tabular-nums">{Math.round(zoom * 100)}%</span>
              <button
                type="button"
                onClick={() => setZoom((z) => Math.min(1.8, +(z + 0.15).toFixed(2)))}
                className="p-1 rounded hover:bg-paper"
                aria-label="放大"
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
            </div>

            <span className="text-rule">|</span>

            <button
              type="button"
              onClick={() => setShowLayoutBoxes((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border transition-colors ${
                showLayoutBoxes
                  ? "border-accent bg-[#e9f1ee] text-accent font-medium"
                  : "border-rule text-ink-2 hover:text-ink"
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>版面框</span>
            </button>

            {returnJump && (
              <>
                <span className="text-rule">|</span>
                <button
                  type="button"
                  onClick={handleReturnJump}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-accent/40 bg-[#e9f1ee] text-accent font-medium hover:bg-[#dce9e4] transition-colors"
                >
                  <Undo2 className="w-3.5 h-3.5" />
                  <span>返回第 {returnJump.page + 1} 页</span>
                </button>
              </>
            )}
          </div>
        </section>

        {/* Right workbench panel (min 360px) */}
        <aside className="w-[400px] min-w-[360px] border-l border-rule bg-sheet flex flex-col shrink-0">
          <div className="h-10 px-2 border-b border-rule flex items-center gap-1 shrink-0">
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
                className={`px-3 py-1.5 rounded-[6px] text-xs transition-colors ${
                  rightTab === key
                    ? "bg-[#e9f1ee] text-accent font-medium"
                    : "text-ink-2 hover:text-ink hover:bg-paper"
                }`}
              >
                {label}
              </button>
            ))}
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
                  parsed={parsed}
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
