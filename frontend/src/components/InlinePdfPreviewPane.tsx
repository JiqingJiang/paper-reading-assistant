import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api, type CitationItem } from "@/api/client";
import { PdfPageCanvas, type HighlightBox } from "@/components/PdfPageCanvas";

interface InlinePdfPreviewPaneProps {
  paperId: string;
  citation?: CitationItem | null;
  sessionId?: string | null;
  onClose: () => void;
}

export function InlinePdfPreviewPane({
  paperId,
  citation,
  sessionId,
  onClose,
}: InlinePdfPreviewPaneProps) {
  const [currentPage, setCurrentPage] = useState(0);
  const [zoom, setZoom] = useState(1.0);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const pageRefs = useRef<Record<number, HTMLDivElement | null>>({});

  const { data: paper, isLoading: loadingPaper } = useQuery({
    queryKey: ["paper", paperId],
    queryFn: () => api.getPaper(paperId),
    enabled: Boolean(paperId),
  });

  const { data: parsed } = useQuery({
    queryKey: ["paper-parsed", paperId],
    queryFn: () => api.getParsedDocument(paperId),
    enabled: Boolean(paperId) && paper?.status === "ready",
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

  const highlights = useMemo<HighlightBox[]>(() => {
    const spans = citation?.highlights ?? [];
    if (spans.length === 0) return [];
    const ts = `${citation?.chunk_id ?? "c"}-${citation?.id ?? 0}`;
    return spans.map((sp, i) => ({
      page: sp.page,
      x0: sp.bbox.x0,
      y0: sp.bbox.y0,
      x1: sp.bbox.x1,
      y1: sp.bbox.y1,
      key: `inline-cit-${ts}-${i}`,
    }));
  }, [citation]);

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

  // Jump to cited page & highlight region whenever paper/citation changes
  useEffect(() => {
    if (paper?.status !== "ready") return;
    const spans = citation?.highlights ?? [];
    const targetPage = spans.length > 0 ? spans[0].page : (citation?.page_start ?? 0);
    const pageMeta = pagesList[targetPage];
    const yRatio =
      spans.length > 0 && pageMeta ? spans[0].bbox.y0 / Math.max(1, pageMeta.height) : 0;

    const timer = window.setTimeout(() => {
      scrollToLocation(targetPage, yRatio, "auto");
    }, 80);
    return () => window.clearTimeout(timer);
  }, [paperId, paper?.status, citation, pagesList, scrollToLocation]);

  const handleViewportScroll = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container) return;
    const containerRect = container.getBoundingClientRect();
    const anchorY = containerRect.top + containerRect.height * 0.3;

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

  const targetPageForEager =
    citation?.highlights?.[0]?.page ?? citation?.page_start ?? currentPage;

  return (
    <section className="relative flex-1 min-w-0 flex flex-col bg-[#f1f0ec]">
      {/* Top PDF Preview Bar */}
      <header className="h-14 px-4 border-b border-rule/90 bg-sheet flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <FileText className="w-4 h-4 text-accent shrink-0" />
          <h2 className="text-[13.5px] font-bold text-ink truncate" title={paper?.title || paper?.filename}>
            {paper?.title || paper?.filename || "正在加载论文…"}
          </h2>
          {citation && (
            <span className="px-2 py-0.5 rounded-full bg-accent-soft text-accent text-[11px] font-semibold whitespace-nowrap shrink-0">
              [{citation.id}] 第 {(citation.page_start ?? 0) + 1} 页
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <Link
            to={`/papers/${paperId}`}
            state={{
              highlightCitation: citation ?? undefined,
              fromChat: true,
              fromSessionId: sessionId ?? undefined,
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rule bg-paper/60 hover:bg-paper text-xs font-medium text-ink-2 hover:text-accent whitespace-nowrap transition-colors"
            title="打开完整单篇精读页（含章节目录与结构化解析）"
          >
            <span>完整精读</span>
            <ExternalLink className="w-3 h-3" />
          </Link>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rule bg-sheet hover:bg-paper text-xs font-medium text-ink-2 hover:text-ink whitespace-nowrap transition-colors"
            title="收起 PDF 原文，恢复宽屏对话"
          >
            <X className="w-3.5 h-3.5" />
            <span>收起原文</span>
          </button>
        </div>
      </header>

      {/* Continuous PDF Viewport */}
      <div
        ref={scrollContainerRef}
        onScroll={handleViewportScroll}
        className="flex-1 overflow-auto px-5 pt-5 pb-20"
      >
        {loadingPaper ? (
          <div className="h-full flex items-center justify-center text-xs text-ink-2">
            正在加载 PDF 原文…
          </div>
        ) : !paper ? (
          <div className="h-full flex items-center justify-center text-xs text-unsupported">
            未找到对应论文文件
          </div>
        ) : paper.status !== "ready" ? (
          <div className="h-full flex items-center justify-center text-xs text-ink-2">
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
                  showLayoutBoxes={false}
                  blocks={[]}
                  activeBlockId={null}
                  highlights={highlights}
                  eager={Math.abs(pg.index - targetPageForEager) <= 1}
                  onSelectBlock={() => {}}
                />
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Floating Glassmorphic Page & Zoom Controls */}
      <div className="pointer-events-none absolute bottom-4 inset-x-0 flex justify-center px-4 z-20">
        <div className="pointer-events-auto saas-glass border border-rule/90 shadow-elevated rounded-full px-3.5 py-1.5 flex items-center gap-2.5 text-xs text-ink-2">
          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={currentPage <= 0}
              onClick={() => scrollToLocation(Math.max(0, currentPage - 1))}
              className="p-1 rounded-full hover:bg-paper text-ink disabled:opacity-30 transition-colors"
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
              className="p-1 rounded-full hover:bg-paper text-ink disabled:opacity-30 transition-colors"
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
              className="p-1 rounded-full hover:bg-paper text-ink transition-colors"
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
              className="p-1 rounded-full hover:bg-paper text-ink transition-colors"
              aria-label="放大"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
