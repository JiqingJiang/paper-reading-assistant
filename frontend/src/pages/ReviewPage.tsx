import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api, type ReviewDraftPublic } from "@/api/client";

export function ReviewPage() {
  const qc = useQueryClient();
  const [topic, setTopic] = useState("");
  const [style, setStyle] = useState<"gbt7714" | "apa">("gbt7714");
  const [active, setActive] = useState<ReviewDraftPublic | null>(null);

  const { data: reviews = [] } = useQuery({
    queryKey: ["reviews"],
    queryFn: api.listReviews,
  });

  const createMutation = useMutation({
    mutationFn: () => api.createReview({ topic, citation_style: style }),
    onSuccess: (created) => {
      setActive(created);
      setTopic("");
      qc.invalidateQueries({ queryKey: ["reviews"] });
    },
  });

  const draftMutation = useMutation({
    mutationFn: (id: string) => api.generateReviewDraft(id),
    onSuccess: (updated) => {
      setActive(updated);
      qc.invalidateQueries({ queryKey: ["reviews"] });
    },
  });

  const current = active ?? reviews[0] ?? null;

  return (
    <div className="p-8 max-w-[1280px] mx-auto space-y-5">
      {/* Mandatory Compliance Banner (specs/06 §3.2, Anti-goal A3) */}
      <div className="px-4 py-2.5 rounded-[8px] border border-partial/40 bg-[#fdf6e7] text-partial text-xs">
        合规提示：这是基于你的文献生成的<strong>草稿</strong>，请逐句核对引用出处并用自己的语言改写，再用于任何提交的作业或论文。
      </div>

      <header className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-[20px] font-semibold text-ink">文献综述草稿</h1>
        {current && (
          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() =>
                api.downloadAuthedFile(
                  `/reviews/${current.id}/export?format=docx&style=${style}`,
                  `review-${style}.docx`
                )
              }
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-[6px] border border-rule bg-sheet hover:bg-paper"
            >
              <Download className="w-3.5 h-3.5" />
              <span>导出 Word (.docx)</span>
            </button>
            <button
              type="button"
              onClick={() =>
                api.downloadAuthedFile(
                  `/reviews/${current.id}/export?format=md&style=${style}`,
                  `review-${style}.md`
                )
              }
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-[6px] border border-rule bg-sheet hover:bg-paper"
            >
              <Download className="w-3.5 h-3.5" />
              <span>导出 Markdown</span>
            </button>
          </div>
        )}
      </header>

      <div className="flex flex-wrap gap-2.5">
        <input
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="输入综述主题，例如：复杂版面学术文献解析与混合检索方法综述"
          className="flex-1 min-w-[280px] px-3 py-2 border border-rule rounded-[6px] bg-sheet text-sm"
        />
        <select
          value={style}
          onChange={(e) => setStyle(e.target.value as "gbt7714" | "apa")}
          className="px-3 py-2 border border-rule rounded-[6px] bg-sheet text-sm"
        >
          <option value="gbt7714">GB/T 7714-2015</option>
          <option value="apa">APA 7</option>
        </select>
        <button
          type="button"
          disabled={!topic.trim() || createMutation.isPending}
          onClick={() => createMutation.mutate()}
          className="px-4 py-2 rounded-[6px] bg-accent text-white text-sm font-medium disabled:opacity-40"
        >
          生成综述提纲
        </button>
      </div>

      {current && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          <div className="bg-sheet border border-rule rounded-[8px] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink">提纲确认</h2>
              <button
                type="button"
                disabled={draftMutation.isPending}
                onClick={() => draftMutation.mutate(current.id)}
                className="px-3 py-1 rounded-[6px] bg-accent text-white text-xs"
              >
                {draftMutation.isPending ? "正在撰写…" : "确认并逐节生成"}
              </button>
            </div>
            <ul className="space-y-2 text-xs">
              {(current.outline ?? []).map((sec, i) => (
                <li key={i} className="p-2.5 rounded-[6px] bg-paper border border-rule text-ink">
                  {String((sec as { title?: string }).title ?? `第 ${i + 1} 节`)}
                </li>
              ))}
            </ul>
          </div>

          <div className="lg:col-span-2 bg-sheet border border-rule rounded-[8px] p-6 space-y-5">
            <h2 className="text-base font-semibold text-ink">{current.topic}</h2>
            {(current.sections ?? []).length === 0 ? (
              <p className="text-xs text-ink-2">请确认左侧提纲后点击“确认并逐节生成”。</p>
            ) : (
              (current.sections ?? []).map((sec, idx) => (
                <article key={idx} className="space-y-1.5">
                  <h3 className="text-sm font-semibold text-ink">
                    {String((sec as { title?: string }).title ?? "")}
                  </h3>
                  <div className="reading-prose text-ink whitespace-pre-wrap">
                    {String((sec as { content?: string }).content ?? "")}
                  </div>
                </article>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
