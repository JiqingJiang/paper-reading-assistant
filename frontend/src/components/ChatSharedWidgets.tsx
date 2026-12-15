import type { KeyboardEvent } from "react";
import { Sparkles } from "lucide-react";
import type { MethodologyPublic } from "@/api/client";

const EXPLORATORY_METHODOLOGY_IDS = new Set([
  "builtin:paper_reviewer",
  "builtin:multi_innovation_gap",
]);

export function isExploratoryMethodology(id?: string | null): boolean {
  return Boolean(id && EXPLORATORY_METHODOLOGY_IDS.has(id));
}

export function extractModelFromUsage(usage: unknown): string | undefined {
  if (usage && typeof usage === "object" && "model" in usage) {
    const val = (usage as Record<string, unknown>).model;
    return typeof val === "string" && val.trim() ? val : undefined;
  }
  return undefined;
}

export function filterMentionCandidates(
  methodologies: MethodologyPublic[],
  query: string
): MethodologyPublic[] {
  const q = query.trim().toLowerCase();
  if (!q) return methodologies;
  return methodologies.filter(
    (m) => m.name.toLowerCase().includes(q) || m.description.toLowerCase().includes(q)
  );
}

/** Shared keyboard handler for @ methodology mention popover; returns true if handled. */
export function handleMentionKeyDown(
  e: KeyboardEvent<HTMLTextAreaElement>,
  candidates: MethodologyPublic[],
  activeIdx: number,
  setIdx: (fn: (prev: number) => number) => void,
  onPick: (m: MethodologyPublic) => void,
  onDismiss: () => void
): boolean {
  if (candidates.length === 0) return false;
  if (e.key === "ArrowDown") {
    e.preventDefault();
    setIdx((i) => (i + 1) % candidates.length);
    return true;
  }
  if (e.key === "ArrowUp") {
    e.preventDefault();
    setIdx((i) => (i - 1 + candidates.length) % candidates.length);
    return true;
  }
  if (e.key === "Enter" || e.key === "Tab") {
    e.preventDefault();
    onPick(candidates[Math.min(activeIdx, candidates.length - 1)]);
    return true;
  }
  if (e.key === "Escape") {
    e.preventDefault();
    onDismiss();
    return true;
  }
  return false;
}

export function AppliedMethodologyBadge({
  methodology,
}: {
  methodology: { id: string; name: string; source: string };
}) {
  const label =
    methodology.source === "auto"
      ? `AI 已自动导入方法论：${methodology.name}`
      : methodology.source === "mention"
        ? `已按 @ 调用方法论：${methodology.name}`
        : `已启用方法论：${methodology.name}`;
  return (
    <div className="inline-flex items-center gap-1 text-[11px] text-accent bg-accent-soft/80 border border-accent/25 rounded-[5px] px-2 py-0.5">
      <Sparkles className="w-3 h-3 shrink-0" />
      <span>{label}</span>
    </div>
  );
}

export function RewrittenQueryBanner({ query, compact = false }: { query: string; compact?: boolean }) {
  return (
    <div
      className={`text-[11px] text-ink-2 bg-paper/70 border border-rule/80 rounded-[5px] py-1 ${
        compact ? "px-2" : "px-2.5"
      }`}
    >
      已结合上下文理解为：<span className="text-ink">{query}</span>
    </div>
  );
}

export function ThinkingProcessBlock({
  thinkingText,
  compact = false,
}: {
  thinkingText: string;
  compact?: boolean;
}) {
  return (
    <details
      className={`border border-rule/80 rounded-[6px] bg-paper/60 text-ink-2 ${
        compact ? "text-[11px]" : "text-xs"
      }`}
    >
      <summary className="px-2.5 py-1 cursor-pointer select-none hover:text-ink font-medium">
        思考过程（{thinkingText.length} 字）
      </summary>
      <div
        className={`px-2.5 pb-2 pt-1 border-t border-rule/60 whitespace-pre-wrap leading-relaxed overflow-y-auto ${
          compact ? "max-h-48" : "max-h-56"
        }`}
      >
        {thinkingText}
      </div>
    </details>
  );
}
