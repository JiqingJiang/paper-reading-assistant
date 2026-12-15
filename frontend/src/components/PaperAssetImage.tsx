import { useEffect, useState } from "react";
import { Maximize2, X } from "lucide-react";
import { api } from "@/api/client";

const blobCache = new Map<string, string>();

interface Props {
  paperId: string;
  blockId: string;
  alt?: string;
  compact?: boolean;
}

export function PaperAssetImage({ paperId, blockId, alt, compact = false }: Props) {
  const cacheKey = `${paperId}:${blockId}`;
  const [src, setSrc] = useState<string | null>(() => blobCache.get(cacheKey) ?? null);
  const [failed, setFailed] = useState(false);
  const [zoomed, setZoomed] = useState(false);

  useEffect(() => {
    const cached = blobCache.get(cacheKey);
    if (cached) {
      setSrc(cached);
      setFailed(false);
      return;
    }
    let cancelled = false;
    setFailed(false);
    api
      .fetchBlockImageBlobUrl(paperId, blockId)
      .then((url) => {
        blobCache.set(cacheKey, url);
        if (!cancelled) setSrc(url);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [cacheKey, paperId, blockId]);

  if (failed) {
    return (
      <div className="my-2 px-3 py-2 rounded-[6px] border border-rule bg-paper/60 text-xs text-ink-2">
        {alt || "论文图表预览不可用"}
      </div>
    );
  }

  if (!src) {
    return (
      <div className="my-2 h-24 rounded-[6px] border border-rule bg-paper/40 flex items-center justify-center text-xs text-ink-2">
        正在加载论文图表…
      </div>
    );
  }

  return (
    <>
      <figure className="my-2 group relative rounded-[6px] border border-rule bg-white overflow-hidden">
        <button
          type="button"
          onClick={() => setZoomed(true)}
          className="block w-full text-left cursor-zoom-in relative"
          title="点击查看大图"
        >
          <img
            src={src}
            alt={alt || "论文图表"}
            className={`w-full object-contain bg-white ${compact ? "max-h-48" : "max-h-80"}`}
          />
          <span className="absolute top-2 right-2 p-1 rounded-[5px] bg-black/55 text-white opacity-0 group-hover:opacity-100 transition-opacity">
            <Maximize2 className="w-3.5 h-3.5" />
          </span>
        </button>
        {alt && (
          <figcaption className="px-2.5 py-1.5 border-t border-rule bg-paper/50 text-[11px] text-ink-2 truncate">
            {alt}
          </figcaption>
        )}
      </figure>

      {zoomed && (
        <div
          className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-6"
          onClick={() => setZoomed(false)}
        >
          <div
            className="relative max-w-5xl max-h-[90vh] bg-white rounded-[10px] p-3 shadow-2xl flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setZoomed(false)}
              className="absolute top-2 right-2 p-1.5 rounded-full bg-paper border border-rule text-ink hover:text-accent"
              aria-label="关闭大图"
            >
              <X className="w-4 h-4" />
            </button>
            <img
              src={src}
              alt={alt || "论文图表"}
              className="max-h-[80vh] max-w-full object-contain"
            />
            {alt && <p className="mt-2 text-xs text-ink-2 text-center">{alt}</p>}
          </div>
        </div>
      )}
    </>
  );
}
