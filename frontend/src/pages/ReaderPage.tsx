import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Layers,
  PanelLeftClose,
  PanelLeftOpen,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api, type CitationItem, type ParsedBlock } from "@/api/client";
import { PdfPageCanvas, type HighlightBox } from "@/components/PdfPageCanvas";
import { ParsedPanel } from "@/components/ParsedPanel";
import { QaPanel } from "@/components/QaPanel";
import { PaperCardPanel } from "@/components/PaperCardPanel";

type RightTab = "qa" | "card" | "parsed" | "notes";

export function ReaderPage() {
  const { id } = useParams<{ id: string }>();
  const [currentPage, setCurrentPage] = useState(0);
  const [zoom, setZoom] = useState(1.0);
  const [showToc, setShowToc] = useState(true);
  const [showLayoutBoxes, setShowLayoutBoxes] = useState(false);
  const [rightTab, setRightTab] = useState<RightTab>("qa");
  const [activeBlockId, setActiveBlockId] = useState<string | null>(null);
  const [highlights, setHighlights] = useState<HighlightBox[]>([]);

  const { data: paper, isLoading: loadingPaper } = useQuery({
    queryKey: ["paper", id],
    queryFn: () => api.getPaper(id!),
    enabled: Boolean(id),
  });

  const { data: parsed, isLoading: loadingParsed } = useQuery({
    queryKey: ["paper-parsed", id],
    queryFn: () => api.getParsedDocument(id!),
    enabled: Boolean(id) && paper?.status === "ready",
    retry: false,
  });

  const totalPages = parsed?.pages?.length ?? paper?.page_count ?? 1;

  // Keyboard navigation j/k (specs/08 §5)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (e.key === "j") setCurrentPage((p) => Math.min(totalPages - 1, p + 1));
      if (e.key === "k") setCurrentPage((p) => Math.max(0, p - 1));
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [totalPages]);

  const headings = useMemo(() => {
    if (!parsed) return [];
    return (parsed.blocks ?? [])
      .filter((b) => b.type === "heading" && b.order >= 0)
      .sort((a, b) => a.order - b.order);
  }, [parsed]);

  const locateBlock = (blk: ParsedBlock) => {
    const sp = blk.spans[0];
    if (!sp) return;
    setCurrentPage(sp.page);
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
  };

  const locateCitation = (cit: CitationItem) => {
    const spans = cit.highlights ?? [];
    if (spans.length === 0) {
      setCurrentPage(cit.page_start ?? 0);
      return;
    }
    setCurrentPage(spans[0].page);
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
  };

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

  const pageMeta = parsed?.pages?.[currentPage] ?? {
    index: currentPage,
    width: 595,
    height: 842,
    image_path: "",
    is_ocr: false,
    columns_detected: 1,
  };
  const pageBlocks = (parsed?.blocks ?? []).filter((b) =>
    b.spans.some((s) => s.page === currentPage)
  );

  return (
    <div className="h-full flex flex-col bg-paper">
      {/* Top bar (specs/08 §3) */}
      <header className="h-12 px-4 border-b border-rule bg-sheet flex items-center justify-between gap-4 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <Link
            to="/library"
            className="inline-flex items-center gap-1 text-xs text-ink-2 hover:text-ink shrink-0"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>文献库</span>
          </Link>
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

        {/* Center PDF viewport */}
        <section className="flex-1 min-w-0 flex flex-col">
          <div className="flex-1 overflow-auto p-6">
            {paper.status !== "ready" ? (
              <div className="h-full flex items-center justify-center text-sm text-ink-2">
                当前论文状态：{paper.status_detail || paper.status}（{paper.progress}%）
              </div>
            ) : (
              <PdfPageCanvas
                paperId={paper.id}
                pageIndex={currentPage}
                pageWidth={pageMeta.width}
                pageHeight={pageMeta.height}
                zoom={zoom}
                showLayoutBoxes={showLayoutBoxes}
                blocks={pageBlocks}
                activeBlockId={activeBlockId}
                highlights={highlights}
                onSelectBlock={(blk) => {
                  setActiveBlockId(blk.id);
                  setRightTab("parsed");
                }}
              />
            )}
          </div>

          {/* Bottom PDF toolbar */}
          <div className="h-10 px-4 border-t border-rule bg-sheet flex items-center justify-center gap-4 text-xs text-ink-2 shrink-0">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={currentPage <= 0}
                onClick={() => setCurrentPage((p) => Math.max(0, p - 1))}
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
                onClick={() => setCurrentPage((p) => Math.min(totalPages - 1, p + 1))}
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

          <div className="flex-1 overflow-y-auto">
            {rightTab === "qa" ? (
              <QaPanel
                paperId={paper.id}
                paperTitle={paper.title || paper.filename}
                onLocateCitation={locateCitation}
              />
            ) : rightTab === "parsed" ? (
              loadingParsed ? (
                <div className="p-4 text-xs text-ink-2">正在加载结构化解析结果…</div>
              ) : parsed ? (
                <ParsedPanel
                  parsed={parsed}
                  activeBlockId={activeBlockId}
                  onLocateBlock={locateBlock}
                />
              ) : (
                <div className="p-4 text-xs text-ink-2">暂无解析结果。</div>
              )
            ) : rightTab === "card" ? (
              <PaperCardPanel paperId={paper.id} />
            ) : (
              <div className="p-4 text-xs text-ink-2 space-y-2">
                <p>可在左侧导航「笔记」页管理全部研究笔记与 Markdown 导出。</p>
                <Link to="/notes" className="text-accent underline">
                  打开研究笔记
                </Link>
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
