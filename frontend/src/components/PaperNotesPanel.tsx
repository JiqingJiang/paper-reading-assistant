import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bookmark,
  ExternalLink,
  Eye,
  Pencil,
  Plus,
  Save,
  Trash2,
} from "lucide-react";
import { api, type CitationItem, type NotePublic } from "@/api/client";
import { CitationMediaStrip } from "@/components/CitationMediaStrip";
import { MarkdownWithCitations } from "@/components/MarkdownWithCitations";

function getNoteLabel(note: NotePublic): string {
  const first = note.content_md
    .split("\n")
    .map((l) => l.replace(/^#+\s*/, "").trim())
    .find(Boolean);
  return first ? first.slice(0, 26) : "未命名笔记";
}

function getNoteCitations(note: NotePublic): CitationItem[] {
  const ref = (note.source_ref ?? {}) as Record<string, unknown>;
  return Array.isArray(ref.citations) ? (ref.citations as CitationItem[]) : [];
}

interface Props {
  paperId: string;
  currentPage: number;
  onLocateCitation: (citation: CitationItem) => void;
}

export function PaperNotesPanel({ paperId, currentPage, onLocateCitation }: Props) {
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creatingNew, setCreatingNew] = useState(false);
  const [mode, setMode] = useState<"edit" | "preview">("edit");
  const [draftContent, setDraftContent] = useState("");
  const [draftTags, setDraftTags] = useState("");
  const [dirty, setDirty] = useState(false);

  const { data: notes = [], isLoading } = useQuery({
    queryKey: ["paper-notes", paperId],
    queryFn: () => api.listNotes({ paper_id: paperId }),
  });

  const activeNote = useMemo(
    () => (creatingNew ? null : notes.find((n) => n.id === selectedId) ?? notes[0] ?? null),
    [creatingNew, notes, selectedId]
  );

  useEffect(() => {
    if (creatingNew) return;
    if (activeNote) {
      setSelectedId(activeNote.id);
      setDraftContent(activeNote.content_md);
      setDraftTags((activeNote.tags ?? []).join(", "));
      setDirty(false);
    } else if (!isLoading && notes.length === 0) {
      // No notes yet: start directly in quick editor so user can write immediately beside PDF
      setCreatingNew(true);
      setMode("edit");
      setDraftContent("");
      setDraftTags("精读笔记");
      setDirty(false);
    }
  }, [activeNote, creatingNew, isLoading, notes.length]);

  const createMutation = useMutation({
    mutationFn: () =>
      api.createNote({
        paper_id: paperId,
        source_type: "manual",
        content_md: draftContent.trim(),
        tags: draftTags
          .split(/[,，]/)
          .map((t) => t.trim())
          .filter(Boolean),
      }),
    onSuccess: (created) => {
      setCreatingNew(false);
      setSelectedId(created.id);
      setDirty(false);
      qc.invalidateQueries({ queryKey: ["paper-notes", paperId] });
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });

  const updateMutation = useMutation({
    mutationFn: () => {
      if (!activeNote) throw new Error("未选择笔记");
      return api.updateNote(activeNote.id, {
        content_md: draftContent.trim(),
        tags: draftTags
          .split(/[,，]/)
          .map((t) => t.trim())
          .filter(Boolean),
      });
    },
    onSuccess: () => {
      setDirty(false);
      qc.invalidateQueries({ queryKey: ["paper-notes", paperId] });
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteNote,
    onSuccess: () => {
      setSelectedId(null);
      setDirty(false);
      qc.invalidateQueries({ queryKey: ["paper-notes", paperId] });
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });

  const handleStartNew = () => {
    setCreatingNew(true);
    setMode("edit");
    setDraftContent("");
    setDraftTags("精读笔记");
    setDirty(false);
  };

  const handleInsertPageRef = () => {
    const marker = `\n\n> [第 ${currentPage + 1} 页摘记] `;
    setDraftContent((prev) => (prev ? `${prev}${marker}` : `> [第 ${currentPage + 1} 页摘记] `));
    setMode("edit");
    setDirty(true);
  };

  const activeCitations = activeNote ? getNoteCitations(activeNote) : [];
  const saving = createMutation.isPending || updateMutation.isPending;

  return (
    <div className="h-full flex flex-col">
      {/* Top compact bar */}
      <div className="px-3 py-2 border-b border-rule bg-paper/40 flex items-center gap-1.5 shrink-0">
        <select
          value={creatingNew ? "__new__" : activeNote?.id ?? ""}
          onChange={(e) => {
            const val = e.target.value;
            if (val === "__new__") {
              handleStartNew();
            } else {
              setCreatingNew(false);
              setSelectedId(val);
            }
          }}
          className="flex-1 min-w-0 px-2 py-1 text-xs border border-rule rounded-[5px] bg-sheet text-ink truncate"
          aria-label="选择当前论文笔记"
        >
          {creatingNew && <option value="__new__">（新建笔记）</option>}
          {notes.map((n) => (
            <option key={n.id} value={n.id}>
              {getNoteLabel(n)}
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={handleStartNew}
          title="新建本篇笔记"
          className="p-1 rounded-[5px] border border-rule bg-sheet text-ink-2 hover:text-accent shrink-0"
        >
          <Plus className="w-3.5 h-3.5" />
        </button>

        {!creatingNew && activeNote && (
          <button
            type="button"
            onClick={() => deleteMutation.mutate(activeNote.id)}
            title="删除当前笔记"
            className="p-1 rounded-[5px] border border-rule bg-sheet text-ink-2 hover:text-unsupported shrink-0"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        )}

        <Link
          to="/notes"
          state={{ noteId: activeNote?.id }}
          title="在全局笔记工作台打开"
          className="p-1 rounded-[5px] border border-rule bg-sheet text-ink-2 hover:text-accent shrink-0"
        >
          <ExternalLink className="w-3.5 h-3.5" />
        </Link>
      </div>

      {/* Sub-toolbar: Edit / Preview toggle & Insert Page Marker */}
      <div className="px-3 py-1.5 border-b border-rule/70 bg-sheet flex items-center justify-between gap-2 shrink-0 text-[11px]">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setMode("edit")}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] ${
              mode === "edit"
                ? "bg-accent-soft text-accent font-medium"
                : "text-ink-2 hover:text-ink"
            }`}
          >
            <Pencil className="w-3 h-3" />
            <span>边看边写</span>
          </button>
          <button
            type="button"
            disabled={creatingNew && !draftContent.trim()}
            onClick={() => setMode("preview")}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] disabled:opacity-40 ${
              mode === "preview"
                ? "bg-accent-soft text-accent font-medium"
                : "text-ink-2 hover:text-ink"
            }`}
          >
            <Eye className="w-3 h-3" />
            <span>预览溯源</span>
          </button>
        </div>

        <button
          type="button"
          onClick={handleInsertPageRef}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] border border-rule bg-paper/60 text-ink-2 hover:text-accent hover:border-accent/40"
          title="在笔记末尾插入当前 PDF 页码标记"
        >
          <Bookmark className="w-3 h-3" />
          <span>记第 {currentPage + 1} 页</span>
        </button>
      </div>

      {/* Main editor / preview area */}
      <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
        {mode === "edit" ? (
          <div className="flex-1 min-h-0 flex flex-col p-3 gap-2.5">
            <input
              value={draftTags}
              onChange={(e) => {
                setDraftTags(e.target.value);
                setDirty(true);
              }}
              placeholder="标签（逗号分隔，例如：核心方法, 实验细节）"
              className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40 text-ink focus:outline-none focus:border-accent shrink-0"
            />
            <textarea
              value={draftContent}
              onChange={(e) => {
                setDraftContent(e.target.value);
                setDirty(true);
              }}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "s") {
                  e.preventDefault();
                  if (draftContent.trim() && !saving) {
                    if (creatingNew) createMutation.mutate();
                    else updateMutation.mutate();
                  }
                }
              }}
              placeholder="边看左侧 PDF 边记录 Markdown 笔记…&#10;支持从「问答」页批量选入聊天记录，或点击上方「记第 X 页」插入页码标记（Cmd/Ctrl+S 快速保存）。"
              className="flex-1 w-full p-3 text-xs leading-relaxed border border-rule rounded-[6px] bg-paper/30 text-ink font-mono resize-none focus:outline-none focus:border-accent"
            />
            <div className="flex items-center justify-between text-[11px] text-ink-2 shrink-0">
              <span>{dirty ? "有未保存更改" : creatingNew ? "输入后点击保存" : "已同步"}</span>
              <button
                type="button"
                disabled={!draftContent.trim() || saving}
                onClick={() => (creatingNew ? createMutation.mutate() : updateMutation.mutate())}
                className="inline-flex items-center gap-1 px-3 py-1 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-40"
              >
                <Save className="w-3.5 h-3.5" />
                <span>{saving ? "保存中…" : creatingNew ? "保存新笔记" : "保存更改"}</span>
              </button>
            </div>
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {draftContent.trim() ? (
              <>
                <MarkdownWithCitations
                  content={draftContent}
                  citations={activeCitations}
                  onLocateCitation={onLocateCitation}
                  compact
                />
                {activeCitations.length > 0 && (
                  <CitationMediaStrip
                    citations={activeCitations}
                    onLocateCitation={onLocateCitation}
                  />
                )}
              </>
            ) : (
              <p className="text-xs text-ink-2 text-center py-8">当前笔记为空，切换到「边看边写」开始记录。</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
