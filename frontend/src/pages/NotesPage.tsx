import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Trash2 } from "lucide-react";
import { api } from "@/api/client";

export function NotesPage() {
  const qc = useQueryClient();
  const [content, setContent] = useState("");
  const [search, setSearch] = useState("");

  const { data: notes = [] } = useQuery({
    queryKey: ["notes", search],
    queryFn: () => api.listNotes({ q: search || undefined }),
  });

  const createMutation = useMutation({
    mutationFn: () => api.createNote({ content_md: content, source_type: "manual" }),
    onSuccess: () => {
      setContent("");
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteNote,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notes"] }),
  });

  return (
    <div className="p-8 max-w-[1200px] mx-auto space-y-5">
      <header className="flex items-center justify-between">
        <h1 className="text-[20px] font-semibold text-ink">研究笔记</h1>
        <button
          type="button"
          onClick={() => api.downloadAuthedFile("/notes/export", "paperlens-notes.md")}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] border border-rule bg-sheet text-xs hover:bg-paper"
        >
          <Download className="w-3.5 h-3.5" />
          <span>导出 Markdown</span>
        </button>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="bg-sheet border border-rule rounded-[8px] p-4 space-y-3">
          <textarea
            rows={6}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="记录你的论文研读笔记（支持 Markdown）…"
            className="w-full p-2.5 border border-rule rounded-[6px] bg-paper/40 text-sm"
          />
          <button
            type="button"
            disabled={!content.trim() || createMutation.isPending}
            onClick={() => createMutation.mutate()}
            className="w-full py-2 rounded-[6px] bg-accent text-white text-sm font-medium disabled:opacity-40"
          >
            保存笔记
          </button>
        </div>

        <div className="lg:col-span-2 space-y-3">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索笔记内容…"
            className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-sheet text-sm"
          />
          {notes.length === 0 ? (
            <div className="p-10 text-center text-xs text-ink-2 bg-sheet border border-rule rounded-[8px]">
              还没有笔记。
            </div>
          ) : (
            notes.map((n) => (
              <div
                key={n.id}
                className="p-4 bg-sheet border border-rule rounded-[8px] flex items-start justify-between gap-4"
              >
                <div className="reading-prose text-sm text-ink whitespace-pre-wrap">
                  {n.content_md}
                </div>
                <button
                  type="button"
                  onClick={() => deleteMutation.mutate(n.id)}
                  className="p-1 text-ink-2 hover:text-unsupported shrink-0"
                  title="删除笔记"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
