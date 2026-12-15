import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, SlidersHorizontal } from "lucide-react";
import { api, type MethodologyPublic } from "@/api/client";
import { MethodologyModal } from "@/components/MethodologyModal";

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

interface Props {
  scope: "paper" | "multi";
  selectedId?: string | null;
  disabled?: boolean;
  variant?: "header" | "composer";
  onSelect: (methodology: MethodologyPublic, expandedPrompt: string) => void;
}

export function MethodologyBar({
  scope,
  selectedId,
  disabled,
  variant = "header",
  onSelect,
}: Props) {
  const [showModal, setShowModal] = useState(false);

  const { data: methodologies = [] } = useQuery({
    queryKey: ["methodologies", scope],
    queryFn: () => api.listMethodologies(scope),
  });

  if (methodologies.length === 0) return null;

  const containerClass =
    variant === "composer"
      ? "flex items-center gap-1.5 flex-wrap"
      : "px-3 py-2 border-b border-rule bg-paper/50 flex items-center gap-1.5 flex-wrap shrink-0";

  return (
    <>
      <div className={containerClass}>
        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-ink-2 mr-0.5 whitespace-nowrap shrink-0">
          <BookOpen className="w-3 h-3 text-accent shrink-0" />
          <span>方法论</span>
        </span>
        {methodologies.slice(0, 6).map((m) => {
          const active = selectedId === m.id;
          return (
            <button
              key={m.id}
              type="button"
              disabled={disabled}
              onClick={() => onSelect(m, formatMethodologyPrompt(m))}
              title={`${m.description || m.name}（点击将全部追问步骤填入输入框，可自由增删编辑后发送）`}
              className={`px-2 py-0.5 rounded-[5px] border text-[11px] font-medium whitespace-nowrap transition-colors disabled:opacity-40 ${
                active
                  ? "border-accent bg-accent-soft text-accent"
                  : "border-accent/25 bg-accent-soft/55 hover:bg-accent-soft text-accent"
              }`}
            >
              {m.name}
            </button>
          );
        })}
        <button
          type="button"
          onClick={() => setShowModal(true)}
          className="ml-auto inline-flex items-center gap-1 px-2 py-0.5 rounded-[5px] border border-rule bg-sheet hover:border-accent/40 text-[11px] text-ink-2 hover:text-ink whitespace-nowrap shrink-0"
          title="查看方法论步骤或新建自定义模板"
        >
          <SlidersHorizontal className="w-3 h-3 shrink-0" />
          <span>管理 / 自定义</span>
        </button>
      </div>

      {showModal && (
        <MethodologyModal
          methodologies={methodologies}
          defaultScope={scope}
          onRun={(m, customFocus) => onSelect(m, formatMethodologyPrompt(m, customFocus))}
          onClose={() => setShowModal(false)}
        />
      )}
    </>
  );
}
