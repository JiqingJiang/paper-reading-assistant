import { Sparkles } from "lucide-react";
import type { MethodologyPublic } from "@/api/client";

/** Expand a methodology playbook into a full editable multi-question prompt. */
export function formatMethodologyPrompt(
  methodology: MethodologyPublic,
  customFocus?: string
): string {
  const header = customFocus?.trim()
    ? `请按「${methodology.name}」分析（聚焦：${customFocus.trim()}）：`
    : `请按「${methodology.name}」逐条分析：`;
  if (!methodology.steps || methodology.steps.length === 0) {
    return customFocus?.trim() || methodology.default_prompt;
  }
  const body = methodology.steps
    .map((st, idx) => {
      const title = st.title.match(/^\d+\./) ? st.title : `${idx + 1}. ${st.title}`;
      return `${title}：${st.question}`;
    })
    .join("\n");
  return `${header}\n${body}`;
}

export interface ActiveMention {
  start: number;
  end: number;
  query: string;
}

/**
 * Detect if the cursor is currently inside an `@query` mention token.
 */
export function extractMentionAtCursor(text: string, cursorPos: number): ActiveMention | null {
  const before = text.slice(0, cursorPos);
  const match = before.match(/(^|[\s\n])@([^\s@]*)$/);
  if (!match) return null;
  const query = match[2];
  const start = cursorPos - query.length - 1; // index of '@'
  return { start, end: cursorPos, query };
}

/**
 * Apply a chosen methodology to the textarea value at the active `@mention`.
 * If the user only typed `@...`, expand all numbered steps; if typed mid-sentence,
 * insert `@<name> ` cleanly so their surrounding instruction stays intact.
 */
export function applyMentionToInput(
  text: string,
  mention: ActiveMention,
  methodology: MethodologyPublic
): string {
  const prefix = text.slice(0, mention.start).trim();
  const suffix = text.slice(mention.end).trim();
  if (!prefix && !suffix) {
    return formatMethodologyPrompt(methodology);
  }
  const beforeRaw = text.slice(0, mention.start);
  const afterRaw = text.slice(mention.end);
  return `${beforeRaw}@${methodology.name} ${afterRaw.replace(/^\s+/, "")}`;
}

interface Props {
  methodologies: MethodologyPublic[];
  query: string;
  activeIndex: number;
  onSelect: (methodology: MethodologyPublic) => void;
  onHover: (idx: number) => void;
}

export function MethodologyMentionPopover({
  methodologies,
  query,
  activeIndex,
  onSelect,
  onHover,
}: Props) {
  if (methodologies.length === 0) return null;

  return (
    <div className="mb-1.5 rounded-[8px] border border-accent/35 bg-sheet shadow-lg overflow-hidden">
      <div className="px-2.5 py-1.5 border-b border-rule bg-paper/70 flex items-center justify-between text-[11px] text-ink-2">
        <span className="inline-flex items-center gap-1 font-medium text-accent">
          <Sparkles className="w-3 h-3" />
          <span>选择方法论 Skill{query ? `（筛选：${query}）` : ""}</span>
        </span>
        <span>↑↓ 选择 · Enter 填入 · Esc 关闭</span>
      </div>
      <ul className="max-h-52 overflow-y-auto py-1">
        {methodologies.map((m, idx) => {
          const highlighted = idx === activeIndex;
          return (
            <li key={m.id}>
              <button
                type="button"
                onMouseEnter={() => onHover(idx)}
                onMouseDown={(e) => {
                  e.preventDefault();
                  onSelect(m);
                }}
                className={`w-full text-left px-3 py-1.5 flex items-start justify-between gap-2 transition-colors ${
                  highlighted ? "bg-accent-soft text-accent" : "text-ink hover:bg-paper"
                }`}
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium truncate">@{m.name}</div>
                  {m.description && (
                    <div className="text-[11px] text-ink-2 truncate mt-0.5">{m.description}</div>
                  )}
                </div>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-paper border border-rule text-ink-2 shrink-0 mt-0.5">
                  {m.steps.length} 步
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
