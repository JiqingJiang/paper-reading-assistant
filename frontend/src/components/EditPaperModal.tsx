import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { api, type PaperSummary } from "@/api/client";

interface EditPaperModalProps {
  paper: PaperSummary;
  onClose: () => void;
}

export function EditPaperModal({ paper, onClose }: EditPaperModalProps) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState(paper.title ?? "");
  const [authorsText, setAuthorsText] = useState((paper.authors ?? []).join(", "));
  const [yearText, setYearText] = useState(paper.year ? String(paper.year) : "");
  const [venue, setVenue] = useState(paper.venue ?? "");
  const [doi, setDoi] = useState(paper.doi ?? "");
  const [tagsText, setTagsText] = useState((paper.tags ?? []).join(", "));
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => {
      const trimmedYear = yearText.trim();
      let parsedYear: number | null = null;
      if (trimmedYear) {
        const y = Number(trimmedYear);
        if (!Number.isInteger(y) || y < 1800 || y > 2100) {
          throw new Error("年份需为 1800–2100 之间的整数");
        }
        parsedYear = y;
      }
      const authors = authorsText
        .split(/[,，、;；]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const tags = tagsText
        .split(/[,，、;；]/)
        .map((s) => s.trim())
        .filter(Boolean);

      return api.updatePaper(paper.id, {
        title: title.trim() || null,
        authors,
        year: parsedYear,
        venue: venue.trim() || null,
        doi: doi.trim() || null,
        tags,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["papers"] });
      queryClient.invalidateQueries({ queryKey: ["paper", paper.id] });
      onClose();
    },
    onError: (err: unknown) => {
      setErrorMsg(err instanceof Error ? err.message : "保存失败，请重试");
    },
  });

  return (
    <div
      className="fixed inset-0 z-50 bg-ink/30 flex items-center justify-center p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-lg bg-sheet border border-rule rounded-[8px] shadow-sm">
        <div className="px-5 py-3.5 border-b border-rule flex items-center justify-between">
          <h2 className="text-sm font-semibold text-ink">编辑文献信息</h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-ink-2 hover:text-ink"
            aria-label="关闭"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            setErrorMsg(null);
            mutation.mutate();
          }}
          className="p-5 space-y-3.5 text-sm"
        >
          <div>
            <label className="block text-xs text-ink-2 mb-1">标题</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="输入论文标题"
              className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink"
            />
          </div>

          <div>
            <label className="block text-xs text-ink-2 mb-1">作者（多个作者用逗号或顿号分隔）</label>
            <input
              value={authorsText}
              onChange={(e) => setAuthorsText(e.target.value)}
              placeholder="例如：孙嘉泰, 金洲 或 Jiatai Sun, Zhou Jin"
              className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink"
            />
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-xs text-ink-2 mb-1">年份</label>
              <input
                value={yearText}
                onChange={(e) => setYearText(e.target.value)}
                placeholder="2025"
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink"
              />
            </div>
            <div className="col-span-2">
              <label className="block text-xs text-ink-2 mb-1">期刊 / 会议 / 学位类型</label>
              <input
                value={venue}
                onChange={(e) => setVenue(e.target.value)}
                placeholder="例如：ICCAD '24 / 硕士学位论文"
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-ink-2 mb-1">标签（逗号分隔）</label>
              <input
                value={tagsText}
                onChange={(e) => setTagsText(e.target.value)}
                placeholder="例如：SPICE, PTA, GNN"
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink"
              />
            </div>
            <div>
              <label className="block text-xs text-ink-2 mb-1">DOI（可选）</label>
              <input
                value={doi}
                onChange={(e) => setDoi(e.target.value)}
                placeholder="10.1145/..."
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink"
              />
            </div>
          </div>

          {errorMsg && <p className="text-xs text-unsupported">{errorMsg}</p>}

          <div className="pt-2 flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={mutation.isPending}
              className="px-4 py-1.5 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-50"
            >
              {mutation.isPending ? "保存中…" : "保存"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
