import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  Download,
  Eye,
  FolderOpen,
  Pencil,
  Plus,
  Save,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api, type CitationItem, type NotePublic } from "@/api/client";
import { MarkdownWithCitations } from "@/components/MarkdownWithCitations";
import { NoteAiChatPanel } from "@/components/NoteAiChatPanel";
import { ResizeHandle, useResizableWidth } from "@/components/ResizableHandle";

function extractNoteCitations(note: NotePublic): CitationItem[] {
  const ref = (note.source_ref ?? {}) as Record<string, unknown>;
  return Array.isArray(ref.citations) ? (ref.citations as CitationItem[]) : [];
}

function getNoteTitle(note: NotePublic): string {
  const firstLine = note.content_md
    .split("\n")
    .map((l) => l.replace(/^#+\s*/, "").trim())
    .find(Boolean);
  return firstLine ? firstLine.slice(0, 42) : "未命名笔记";
}

export function NotesPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const locState = location.state as { noteId?: string } | null;

  const [search, setSearch] = useState("");
  const [filterType, setFilterType] = useState<"all" | "paper" | "collection">("all");
  const [filterPaperId, setFilterPaperId] = useState<string>("");
  const [filterCollectionId, setFilterCollectionId] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string | null>(locState?.noteId ?? null);
  const [viewMode, setViewMode] = useState<"preview" | "edit">("preview");
  const [showAiChat, setShowAiChat] = useState(true);

  const leftSidebar = useResizableWidth({
    storageKey: "paperlens.notes.leftWidth",
    defaultWidth: 288,
    minWidth: 220,
    maxWidth: 460,
    side: "left",
  });
  const rightSidebar = useResizableWidth({
    storageKey: "paperlens.notes.aiWidth",
    defaultWidth: 400,
    minWidth: 320,
    maxWidth: 640,
    side: "right",
  });

  // Editor state
  const [editContent, setEditContent] = useState("");
  const [editTags, setEditTags] = useState("");
  const [editPaperId, setEditPaperId] = useState<string>("");
  const [editCollectionId, setEditCollectionId] = useState<string>("");
  const [creatingNew, setCreatingNew] = useState(false);

  const { data: papersData } = useQuery({
    queryKey: ["papers", { page_size: 100 }],
    queryFn: () => api.listPapers({ page_size: 100 }),
  });
  const papers = useMemo(() => papersData?.items ?? [], [papersData?.items]);
  const paperMap = useMemo(
    () => new Map(papers.map((p) => [p.id, p.title || p.filename])),
    [papers]
  );

  const { data: collections = [] } = useQuery({
    queryKey: ["collections"],
    queryFn: api.listCollections,
  });
  const collectionMap = useMemo(
    () => new Map(collections.map((c) => [c.id, c.name])),
    [collections]
  );

  const { data: notes = [] } = useQuery({
    queryKey: ["notes", search, filterType, filterPaperId, filterCollectionId],
    queryFn: () =>
      api.listNotes({
        q: search || undefined,
        paper_id: filterType === "paper" && filterPaperId ? filterPaperId : undefined,
        collection_id:
          filterType === "collection" && filterCollectionId ? filterCollectionId : undefined,
      }),
  });

  const activeNote = useMemo(
    () => (creatingNew ? null : notes.find((n) => n.id === selectedId) ?? notes[0] ?? null),
    [creatingNew, notes, selectedId]
  );

  useEffect(() => {
    if (!creatingNew && activeNote) {
      setSelectedId(activeNote.id);
      setEditContent(activeNote.content_md);
      setEditTags((activeNote.tags ?? []).join(", "));
      setEditPaperId(activeNote.paper_id ?? "");
      setEditCollectionId(activeNote.collection_id ?? "");
    }
  }, [activeNote, creatingNew]);

  const createMutation = useMutation({
    mutationFn: () =>
      api.createNote({
        content_md: editContent.trim(),
        source_type: "manual",
        paper_id: editPaperId || null,
        collection_id: editCollectionId || null,
        tags: editTags
          .split(/[,，]/)
          .map((t) => t.trim())
          .filter(Boolean),
      }),
    onSuccess: (created) => {
      setCreatingNew(false);
      setSelectedId(created.id);
      setViewMode("preview");
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });

  const updateMutation = useMutation({
    mutationFn: () => {
      if (!activeNote) throw new Error("未选择笔记");
      return api.updateNote(activeNote.id, {
        content_md: editContent.trim(),
        paper_id: editPaperId || null,
        collection_id: editCollectionId || null,
        tags: editTags
          .split(/[,，]/)
          .map((t) => t.trim())
          .filter(Boolean),
      });
    },
    onSuccess: () => {
      setViewMode("preview");
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteNote,
    onSuccess: () => {
      setSelectedId(null);
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });

  const startNewNote = () => {
    setCreatingNew(true);
    setViewMode("edit");
    setEditContent("");
    setEditTags("");
    setEditPaperId(filterType === "paper" ? filterPaperId : "");
    setEditCollectionId(filterType === "collection" ? filterCollectionId : "");
  };

  const handleLocateCitation = (cit: CitationItem) => {
    navigate(`/papers/${cit.paper_id}`, {
      state: {
        highlightCitation: cit,
        fromNotes: true,
        fromNoteId: activeNote?.id,
      },
    });
  };

  const handleAppendAiToCurrentNote = async (markdown: string) => {
    if (!activeNote) return;
    const base = (viewMode === "edit" ? editContent : activeNote.content_md).trimEnd();
    const nextContent = `${base}\n\n---\n\n### AI 讨论补充\n\n${markdown}`;
    await api.updateNote(activeNote.id, { content_md: nextContent });
    setEditContent(nextContent);
    qc.invalidateQueries({ queryKey: ["notes"] });
  };

  const handleCreateNoteFromAi = async (markdown: string) => {
    const created = await api.createNote({
      content_md: markdown,
      source_type: "qa",
      paper_id: activeNote?.paper_id ?? null,
      collection_id: activeNote?.collection_id ?? null,
      tags: ["笔记讨论"],
    });
    setCreatingNew(false);
    setSelectedId(created.id);
    setViewMode("preview");
    qc.invalidateQueries({ queryKey: ["notes"] });
  };

  const activeCitations = activeNote ? extractNoteCitations(activeNote) : [];

  return (
    <div className="h-full flex bg-paper">
      {/* Left sidebar: search, filter & notes list */}
      <aside
        style={{ width: leftSidebar.width }}
        className="border-r border-rule bg-sheet flex flex-col shrink-0"
      >
        <div className="p-3.5 border-b border-rule space-y-2.5">
          <div className="flex items-center justify-between">
            <h1 className="text-sm font-semibold text-ink">双向锚定笔记（{notes.length}）</h1>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={startNewNote}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-[5px] bg-accent text-white text-xs font-medium hover:bg-accent-hover"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>新建</span>
              </button>
              <button
                type="button"
                onClick={() => api.downloadAuthedFile("/notes/export", "paperlens-notes.md")}
                className="p-1.5 rounded-[5px] border border-rule text-ink-2 hover:text-ink"
                title="导出全部笔记为 Markdown"
              >
                <Download className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索笔记内容…"
            className="w-full px-2.5 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-xs"
          />

          <div className="flex items-center gap-1 text-[11px]">
            {(
              [
                ["all", "全部"],
                ["paper", "按论文"],
                ["collection", "按文献集"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFilterType(k)}
                className={`flex-1 py-1 rounded-[5px] font-medium ${
                  filterType === k
                    ? "bg-accent-soft text-accent"
                    : "text-ink-2 hover:bg-paper hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {filterType === "paper" && (
            <select
              value={filterPaperId}
              onChange={(e) => setFilterPaperId(e.target.value)}
              className="w-full px-2 py-1 text-xs border border-rule rounded-[5px] bg-paper/40 text-ink"
            >
              <option value="">全部论文</option>
              {papers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title || p.filename}
                </option>
              ))}
            </select>
          )}

          {filterType === "collection" && (
            <select
              value={filterCollectionId}
              onChange={(e) => setFilterCollectionId(e.target.value)}
              className="w-full px-2 py-1 text-xs border border-rule rounded-[5px] bg-paper/40 text-ink"
            >
              <option value="">全部文献集</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-2.5 space-y-1.5">
          {notes.length === 0 ? (
            <p className="text-xs text-ink-2 text-center py-10 px-4">
              还没有笔记。可在阅读或对话中点击 AI 回复下方的「存为笔记」，或点上方「新建」。
            </p>
          ) : (
            notes.map((n) => {
              const isSelected = !creatingNew && activeNote?.id === n.id;
              const citCount = extractNoteCitations(n).length;
              return (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => {
                    setCreatingNew(false);
                    setSelectedId(n.id);
                    setViewMode("preview");
                  }}
                  className={`w-full text-left p-2.5 rounded-[6px] border transition-colors ${
                    isSelected
                      ? "border-accent/50 bg-accent-soft/70"
                      : "border-transparent hover:bg-paper"
                  }`}
                >
                  <div className="text-xs font-medium text-ink truncate">{getNoteTitle(n)}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-ink-2">
                    <span className="px-1.5 py-0.2 rounded bg-paper border border-rule">
                      {n.source_type === "qa" ? "AI 回答" : "手写"}
                    </span>
                    {citCount > 0 && (
                      <span className="text-accent font-medium">{citCount} 处原文锚点</span>
                    )}
                    {n.collection_id && collectionMap.get(n.collection_id) && (
                      <span className="truncate max-w-[110px]">
                        · {collectionMap.get(n.collection_id)}
                      </span>
                    )}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      <ResizeHandle
        onMouseDown={leftSidebar.onMouseDown}
        onDoubleClick={leftSidebar.onDoubleClick}
        isDragging={leftSidebar.isDragging}
        label="拖动调整笔记列表侧边栏宽度（双击恢复默认）"
      />

      {/* Center pane: Preview (with clickable PDF citation anchors) or Edit & Move */}
      <main className="flex-1 min-w-0 flex flex-col">
        {!creatingNew && !activeNote ? (
          <div className="flex-1 flex items-center justify-center text-sm text-ink-2">
            选择左侧一篇笔记查看或编辑，或点击「新建」记录研读心得。
          </div>
        ) : (
          <>
            <header className="h-12 px-6 border-b border-rule bg-sheet flex items-center justify-between gap-4 shrink-0">
              <div className="flex items-center gap-2 min-w-0 text-xs text-ink-2">
                {creatingNew ? (
                  <span className="font-semibold text-ink text-sm">新建研究笔记</span>
                ) : (
                  <>
                    {activeNote?.paper_id && paperMap.get(activeNote.paper_id) && (
                      <button
                        type="button"
                        onClick={() =>
                          navigate(`/papers/${activeNote.paper_id}`, {
                            state: { fromNotes: true, fromNoteId: activeNote.id },
                          })
                        }
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] bg-accent-soft text-accent hover:bg-accent-soft-hover truncate max-w-[260px]"
                        title="打开关联论文"
                      >
                        <BookOpen className="w-3 h-3 shrink-0" />
                        <span className="truncate">{paperMap.get(activeNote.paper_id)}</span>
                      </button>
                    )}
                    {activeNote?.collection_id && collectionMap.get(activeNote.collection_id) && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] bg-paper border border-rule text-ink-2">
                        <FolderOpen className="w-3 h-3" />
                        <span>{collectionMap.get(activeNote.collection_id)}</span>
                      </span>
                    )}
                  </>
                )}
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {!creatingNew && (
                  <div className="flex items-center rounded-[6px] border border-rule bg-paper/50 p-0.5 text-xs">
                    <button
                      type="button"
                      onClick={() => setViewMode("preview")}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-[4px] ${
                        viewMode === "preview"
                          ? "bg-sheet text-accent font-medium shadow-xs"
                          : "text-ink-2 hover:text-ink"
                      }`}
                    >
                      <Eye className="w-3.5 h-3.5" />
                      <span>阅读 / 溯源</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setViewMode("edit")}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-[4px] ${
                        viewMode === "edit"
                          ? "bg-sheet text-accent font-medium shadow-xs"
                          : "text-ink-2 hover:text-ink"
                      }`}
                    >
                      <Pencil className="w-3.5 h-3.5" />
                      <span>编辑 / 移动</span>
                    </button>
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => setShowAiChat((v) => !v)}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-[6px] border text-xs whitespace-nowrap transition-colors ${
                    showAiChat
                      ? "border-accent/40 bg-accent-soft text-accent font-medium"
                      : "border-rule bg-paper/50 text-ink-2 hover:text-ink"
                  }`}
                  title={showAiChat ? "收起 AI 笔记讨论面板" : "展开 AI 笔记讨论面板"}
                >
                  <Sparkles className="w-3.5 h-3.5 shrink-0" />
                  <span>AI 讨论</span>
                </button>

                {!creatingNew && activeNote && (
                  <button
                    type="button"
                    onClick={() => deleteMutation.mutate(activeNote.id)}
                    className="p-1.5 rounded-[6px] border border-rule text-ink-2 hover:text-unsupported"
                    title="删除笔记"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </header>

            <div className="flex-1 overflow-y-auto p-6">
              {viewMode === "edit" || creatingNew ? (
                <div className="max-w-3xl mx-auto space-y-4">
                  {/* Move / categorize controls */}
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 p-3.5 rounded-[8px] border border-rule bg-sheet">
                    <div>
                      <label className="block text-[11px] text-ink-2 mb-1">归属论文（移动）</label>
                      <select
                        value={editPaperId}
                        onChange={(e) => setEditPaperId(e.target.value)}
                        className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40 text-ink"
                      >
                        <option value="">不绑定特定论文</option>
                        {papers.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.title || p.filename}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-[11px] text-ink-2 mb-1">归属文献集（移动）</label>
                      <select
                        value={editCollectionId}
                        onChange={(e) => setEditCollectionId(e.target.value)}
                        className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40 text-ink"
                      >
                        <option value="">未归入文献集</option>
                        {collections.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-[11px] text-ink-2 mb-1">标签（逗号分隔）</label>
                      <input
                        value={editTags}
                        onChange={(e) => setEditTags(e.target.value)}
                        placeholder="精读, 创新点, 组会"
                        className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40 text-ink"
                      />
                    </div>
                  </div>

                  <textarea
                    rows={16}
                    value={editContent}
                    onChange={(e) => setEditContent(e.target.value)}
                    placeholder="支持 Markdown 与 [1] 引用角标…"
                    className="w-full p-4 rounded-[8px] border border-rule bg-sheet text-sm text-ink leading-relaxed font-mono focus:outline-none focus:border-accent"
                  />

                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        if (creatingNew) {
                          setCreatingNew(false);
                        } else {
                          setViewMode("preview");
                        }
                      }}
                      className="px-3.5 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      disabled={
                        !editContent.trim() || createMutation.isPending || updateMutation.isPending
                      }
                      onClick={() =>
                        creatingNew ? createMutation.mutate() : updateMutation.mutate()
                      }
                      className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-40"
                    >
                      <Save className="w-3.5 h-3.5" />
                      <span>
                        {createMutation.isPending || updateMutation.isPending
                          ? "保存中…"
                          : "保存更改"}
                      </span>
                    </button>
                  </div>
                </div>
              ) : (
                activeNote && (
                  <div className="max-w-3xl mx-auto space-y-5">
                    {activeNote.tags && activeNote.tags.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {activeNote.tags.map((tag) => (
                          <span
                            key={tag}
                            className="px-2 py-0.5 rounded-[4px] bg-accent-soft text-accent text-[11px] font-medium"
                          >
                            #{tag}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="bg-sheet border border-rule rounded-[8px] p-6">
                      <MarkdownWithCitations
                        content={activeNote.content_md}
                        citations={activeCitations}
                        onLocateCitation={handleLocateCitation}
                      />
                    </div>

                    {activeCitations.length > 0 && (
                      <div className="bg-sheet border border-rule rounded-[8px] p-4 space-y-2">
                        <div className="text-xs font-semibold text-ink">
                          双向原文锚点（点击直接跳回对应 PDF 页码并高亮）
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                          {activeCitations.map((c) => (
                            <button
                              key={c.id}
                              type="button"
                              onClick={() => handleLocateCitation(c)}
                              className="text-left p-2.5 rounded-[6px] border border-rule bg-paper/40 hover:border-accent text-xs space-y-1 transition-colors"
                            >
                              <div className="font-medium text-accent">
                                [{c.id}] {c.paper_short} · 第 {(c.page_start ?? 0) + 1} 页
                              </div>
                              <div className="text-ink-2 line-clamp-2">{c.snippet}</div>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )
              )}
            </div>
          </>
        )}
      </main>

      {/* Right sidebar: AI Note Discussion */}
      {showAiChat && (
        <>
          <ResizeHandle
            onMouseDown={rightSidebar.onMouseDown}
            onDoubleClick={rightSidebar.onDoubleClick}
            isDragging={rightSidebar.isDragging}
            label="拖动调整 AI 笔记讨论侧边栏宽度（双击恢复默认）"
          />
          <aside
            style={{ width: rightSidebar.width }}
            className="border-l border-rule bg-sheet flex flex-col shrink-0"
          >
            <NoteAiChatPanel
              activeNote={activeNote}
              visibleNotes={notes}
              liveDraft={viewMode === "edit" || creatingNew ? editContent : null}
              onAppendToCurrentNote={handleAppendAiToCurrentNote}
              onCreateNoteFromAi={handleCreateNoteFromAi}
            />
          </aside>
        </>
      )}
    </div>
  );
}
