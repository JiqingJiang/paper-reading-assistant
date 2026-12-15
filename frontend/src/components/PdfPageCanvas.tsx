import { useEffect, useRef, useState } from "react";
import { api, type ParsedBlock } from "@/api/client";

export interface HighlightBox {
  page: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  key: string;
}

const BLOCK_COLORS: Record<string, { border: string; bg: string; label: string }> = {
  title: { border: "#24584A", bg: "rgba(36,88,74,0.08)", label: "标题" },
  heading: { border: "#1E40AF", bg: "rgba(30,64,175,0.07)", label: "章节" },
  paragraph: { border: "#5A6370", bg: "rgba(90,99,112,0.05)", label: "段落" },
  abstract: { border: "#0F766E", bg: "rgba(15,118,110,0.08)", label: "摘要" },
  table: { border: "#B7791F", bg: "rgba(183,121,31,0.10)", label: "表格" },
  table_caption: { border: "#B7791F", bg: "rgba(183,121,31,0.06)", label: "表注" },
  figure: { border: "#7C3AED", bg: "rgba(124,58,237,0.08)", label: "图片" },
  figure_caption: { border: "#7C3AED", bg: "rgba(124,58,237,0.05)", label: "图注" },
  equation: { border: "#B42318", bg: "rgba(180,35,24,0.07)", label: "公式" },
  reference_item: { border: "#64748B", bg: "rgba(100,116,139,0.05)", label: "文献" },
  page_header: { border: "#CBD5E1", bg: "rgba(203,213,225,0.12)", label: "页眉" },
  page_footer: { border: "#CBD5E1", bg: "rgba(203,213,225,0.12)", label: "页脚" },
  page_number: { border: "#CBD5E1", bg: "rgba(203,213,225,0.12)", label: "页码" },
};

interface Props {
  paperId: string;
  pageIndex: number;
  pageWidth: number;
  pageHeight: number;
  zoom: number;
  showLayoutBoxes: boolean;
  blocks: ParsedBlock[];
  activeBlockId: string | null;
  highlights: HighlightBox[];
  onSelectBlock: (block: ParsedBlock) => void;
  eager?: boolean;
}

export function PdfPageCanvas({
  paperId,
  pageIndex,
  pageWidth,
  pageHeight,
  zoom,
  showLayoutBoxes,
  blocks,
  activeBlockId,
  highlights,
  onSelectBlock,
  eager = false,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [shouldLoad, setShouldLoad] = useState(eager);
  const [imgUrl, setImgUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pageHighlights = highlights.filter((h) => h.page === pageIndex);

  useEffect(() => {
    if (eager || pageHighlights.length > 0) {
      setShouldLoad(true);
    }
  }, [eager, pageHighlights.length]);

  useEffect(() => {
    if (shouldLoad) return;
    const el = containerRef.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setShouldLoad(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setShouldLoad(true);
          observer.disconnect();
        }
      },
      { rootMargin: "700px 0px" }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [shouldLoad]);

  useEffect(() => {
    if (!shouldLoad) return;
    let revoked = false;
    let currentUrl: string | null = null;
    setError(null);

    api
      .fetchPageImageBlobUrl(paperId, pageIndex)
      .then((url) => {
        if (revoked) {
          URL.revokeObjectURL(url);
          return;
        }
        currentUrl = url;
        setImgUrl(url);
      })
      .catch((err) => {
        if (!revoked) setError(err instanceof Error ? err.message : "页面加载失败");
      });

    return () => {
      revoked = true;
      if (currentUrl) URL.revokeObjectURL(currentUrl);
    };
  }, [paperId, pageIndex, shouldLoad]);

  const baseDisplayWidth = Math.round(680 * zoom);
  const aspectRatio = pageHeight / Math.max(1, pageWidth);
  const displayHeight = Math.round(baseDisplayWidth * aspectRatio);

  return (
    <div
      ref={containerRef}
      data-page-index={pageIndex}
      className="relative bg-sheet border border-rule rounded-[2px] mx-auto select-text overflow-hidden shadow-[0_1px_2px_rgba(0,0,0,0.04)]"
      style={{ width: `${baseDisplayWidth}px`, height: `${displayHeight}px` }}
    >
      {error ? (
        <div className="w-full h-full flex items-center justify-center text-xs text-unsupported">
          {error}
        </div>
      ) : !imgUrl ? (
        <div className="w-full h-full flex items-center justify-center text-xs text-ink-2 bg-paper/40">
          {shouldLoad ? `正在渲染第 ${pageIndex + 1} 页…` : `第 ${pageIndex + 1} 页`}
        </div>
      ) : (
        <img
          src={imgUrl}
          alt={`第 ${pageIndex + 1} 页`}
          className="w-full h-full object-contain block pointer-events-none"
        />
      )}

      {/* Subtle page badge */}
      <span className="absolute bottom-1.5 right-2 px-1.5 py-0.5 rounded bg-sheet/85 border border-rule/70 text-[10px] text-ink-2 tabular-nums pointer-events-none">
        {pageIndex + 1}
      </span>

      {/* Layout Bounding Box Overlay (FR-06) */}
      {showLayoutBoxes &&
        blocks.map((blk) =>
          blk.spans
            .filter((sp) => sp.page === pageIndex)
            .map((sp, sIdx) => {
              const left = `${(sp.bbox.x0 / pageWidth) * 100}%`;
              const top = `${(sp.bbox.y0 / pageHeight) * 100}%`;
              const width = `${((sp.bbox.x1 - sp.bbox.x0) / pageWidth) * 100}%`;
              const height = `${((sp.bbox.y1 - sp.bbox.y0) / pageHeight) * 100}%`;
              const style = BLOCK_COLORS[blk.type] || BLOCK_COLORS.paragraph;
              const isSelected = activeBlockId === blk.id;
              return (
                <button
                  key={`${blk.id}-${sIdx}`}
                  type="button"
                  onClick={() => onSelectBlock(blk)}
                  title={`#${blk.order >= 0 ? blk.order : "忽略"} ${style.label}: ${blk.text.slice(0, 60)}`}
                  className="absolute text-left transition-opacity"
                  style={{
                    left,
                    top,
                    width,
                    height,
                    border: `${isSelected ? 2 : 1}px solid ${style.border}`,
                    backgroundColor: isSelected ? "rgba(255,226,122,0.35)" : style.bg,
                  }}
                >
                  <span
                    className="inline-block px-1 text-[10px] leading-tight text-white font-mono"
                    style={{ backgroundColor: style.border }}
                  >
                    {blk.order >= 0 ? `${blk.order}·${style.label}` : style.label}
                  </span>
                </button>
              );
            })
        )}

      {/* Signature Citation / Block Highlighter Sweep (350ms, multiply) */}
      {pageHighlights.map((h) => (
        <div
          key={h.key}
          className="citation-highlight-mark absolute pointer-events-none rounded-[2px]"
          style={{
            left: `${(h.x0 / pageWidth) * 100}%`,
            top: `${(h.y0 / pageHeight) * 100}%`,
            width: `${Math.max(1.5, ((h.x1 - h.x0) / pageWidth) * 100)}%`,
            height: `${Math.max(1.2, ((h.y1 - h.y0) / pageHeight) * 100)}%`,
          }}
        />
      ))}
    </div>
  );
}
