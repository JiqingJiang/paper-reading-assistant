import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCw } from "lucide-react";
import { api } from "@/api/client";

const FIELD_LABELS: Array<[string, string]> = [
  ["one_liner", "一句话贡献"],
  ["problem", "研究问题"],
  ["method", "方法要点"],
  ["experiments", "实验设置"],
  ["conclusions", "主要结论"],
  ["limitations", "局限与未来工作"],
];

export function PaperCardPanel({ paperId }: { paperId: string }) {
  const qc = useQueryClient();
  const { data: card, isLoading } = useQuery({
    queryKey: ["paper-card", paperId],
    queryFn: () => api.getPaperCard(paperId),
  });
  const regen = useMutation({
    mutationFn: () => api.regeneratePaperCard(paperId),
    onSuccess: (next) => qc.setQueryData(["paper-card", paperId], next),
  });

  if (isLoading) return <div className="p-4 text-xs text-ink-2">正在生成速读卡…</div>;
  const content = (card?.content ?? {}) as Record<string, { text?: string }>;

  return (
    <div className="p-4 space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-ink">单篇速读卡</span>
        <button
          type="button"
          disabled={regen.isPending}
          onClick={() => regen.mutate()}
          className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
        >
          <RotateCw className="w-3 h-3" />
          <span>重新生成</span>
        </button>
      </div>
      {FIELD_LABELS.map(([key, label]) => (
        <div key={key} className="p-3 rounded-[6px] border border-rule bg-paper/40 space-y-1">
          <div className="text-xs font-medium text-ink-2">{label}</div>
          <div className="reading-prose text-xs text-ink leading-relaxed">
            {content[key]?.text || "论文未明确说明"}
          </div>
        </div>
      ))}
    </div>
  );
}
