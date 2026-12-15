import { useCallback, useEffect, useRef, useState } from "react";

interface UseResizableWidthOptions {
  storageKey: string;
  defaultWidth: number;
  minWidth: number;
  maxWidth: number;
  /** "left" means sidebar is on the left edge (dragging right increases width); "right" means sidebar is on the right edge (dragging left increases width). */
  side: "left" | "right";
}

function readStoredWidth(key: string, fallback: number, min: number, max: number): number {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed)) return fallback;
    return Math.min(max, Math.max(min, parsed));
  } catch {
    return fallback;
  }
}

export function useResizableWidth({
  storageKey,
  defaultWidth,
  minWidth,
  maxWidth,
  side,
}: UseResizableWidthOptions) {
  const [width, setWidth] = useState<number>(() =>
    readStoredWidth(storageKey, defaultWidth, minWidth, maxWidth)
  );
  const [isDragging, setIsDragging] = useState(false);
  const startXRef = useRef(0);
  const startWidthRef = useRef(width);

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, String(Math.round(width)));
    } catch {
      // Ignore storage errors in private/restricted environments
    }
  }, [storageKey, width]);

  const onMouseDown = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      startXRef.current = e.clientX;
      startWidthRef.current = width;
      setIsDragging(true);
    },
    [width]
  );

  const onDoubleClick = useCallback(() => {
    setWidth(defaultWidth);
  }, [defaultWidth]);

  useEffect(() => {
    if (!isDragging) return;
    const prevCursor = document.body.style.cursor;
    const prevSelect = document.body.style.userSelect;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    const handleMove = (e: MouseEvent) => {
      const delta = side === "left" ? e.clientX - startXRef.current : startXRef.current - e.clientX;
      const next = Math.min(maxWidth, Math.max(minWidth, startWidthRef.current + delta));
      setWidth(next);
    };

    const handleUp = () => {
      setIsDragging(false);
    };

    window.addEventListener("mousemove", handleMove);
    window.addEventListener("mouseup", handleUp);
    return () => {
      document.body.style.cursor = prevCursor;
      document.body.style.userSelect = prevSelect;
      window.removeEventListener("mousemove", handleMove);
      window.removeEventListener("mouseup", handleUp);
    };
  }, [isDragging, maxWidth, minWidth, side]);

  return { width, isDragging, onMouseDown, onDoubleClick };
}

interface ResizeHandleProps {
  onMouseDown: (e: React.MouseEvent) => void;
  onDoubleClick?: () => void;
  isDragging?: boolean;
  className?: string;
  label?: string;
}

export function ResizeHandle({
  onMouseDown,
  onDoubleClick,
  isDragging = false,
  className = "",
  label = "拖动调整侧边栏宽度（双击恢复默认）",
}: ResizeHandleProps) {
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      title={label}
      onMouseDown={onMouseDown}
      onDoubleClick={onDoubleClick}
      className={`group relative w-1.5 -mx-[3px] z-20 cursor-col-resize shrink-0 select-none flex items-center justify-center ${className}`}
    >
      <div
        className={`w-[2px] h-full transition-colors ${
          isDragging
            ? "bg-accent"
            : "bg-transparent group-hover:bg-accent/60"
        }`}
      />
    </div>
  );
}
