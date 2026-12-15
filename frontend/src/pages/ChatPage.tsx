import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookmarkPlus,
  Check,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileText,
  Library,
  ListChecks,
  MessageSquare,
  Pencil,
  Pin,
  Plus,
  Search,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import {
  api,
  type ChatMessagePublic,
  type ChatSessionPublic,
  type CitationItem,
  type MethodologyPublic,
  type SentenceVerdictItem,
} from "@/api/client";
import {
  AppliedMethodologyBadge,
  RewrittenQueryBanner,
  ThinkingProcessBlock,
  extractModelFromUsage,
  filterMentionCandidates,
  handleMentionKeyDown,
  isExploratoryMethodology,
} from "@/components/ChatSharedWidgets";
import {
  CitationMediaStrip,
  appendMediaMarkdownForNote,
  mergeChatItemsIntoNote,
} from "@/components/CitationMediaStrip";
import { InlinePdfPreviewPane } from "@/components/InlinePdfPreviewPane";
import { MarkdownWithCitations, getCitationBadgeMeta } from "@/components/MarkdownWithCitations";
import { formatMethodologyPrompt } from "@/components/MethodologyBar";
import {
  MethodologyMentionPopover,
  applyMentionToInput,
  extractMentionAtCursor,
  type ActiveMention,
} from "@/components/MethodologyMentionPopover";
import {
  ModelSelector,
  ThinkingDepthSelector,
  useSelectedLlmModel,
  useThinkingDepth,
} from "@/components/ModelSelector";
import { PaperAssetImage } from "@/components/PaperAssetImage";
import { ResizeHandle, useResizableWidth } from "@/components/ResizableHandle";
import { SessionMemoryModal } from "@/components/SessionMemoryModal";

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "streaming" | "complete" | "error";
  rewrittenQuery?: string;
  appliedMethodology?: { id: string; name: string; source: string };
  citations: CitationItem[];
  verdicts: SentenceVerdictItem[];
  stepsCount: number;
  modelName?: string;
  thinkingText?: string;
}

interface ActivePdfPreview {
  paperId: string;
  citation?: CitationItem | null;
}

function mapStoredTurn(m: ChatMessagePublic): ChatTurn {
  return {
    id: m.id,
    role: m.role === "user" ? "user" : "assistant",
    content: m.content,
    status: "complete",
    citations: (m.citations as unknown as CitationItem[]) ?? [],
    verdicts: (m.verdicts as unknown as SentenceVerdictItem[]) ?? [],
    stepsCount: Array.isArray(m.agent_steps) ? m.agent_steps.length : 0,
    modelName: extractModelFromUsage(m.usage),
  };
}

export function ChatPage() {
  const location = useLocation();
  const queryClient = useQueryClient();

  const { data: papersData } = useQuery({
    queryKey: ["papers", { page_size: 100 }],
    queryFn: () => api.listPapers({ page_size: 100 }),
  });
  const papers = useMemo(() => papersData?.items ?? [], [papersData?.items]);
  const paperMap = useMemo(() => new Map(papers.map((p) => [p.id, p])), [papers]);

  const { data: rawSessions = [] } = useQuery({
    queryKey: ["chat-sessions"],
    queryFn: api.listChatSessions,
  });
  const allSessions = useMemo(
    () => rawSessions.filter((s) => s.scope_type !== "notes"),
    [rawSessions]
  );

  // Per-session isolated state
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [scopeMode, setScopeMode] = useState<"custom" | "library">("custom");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [loadingSession, setLoadingSession] = useState(false);
  const [updatingScope, setUpdatingScope] = useState(false);
  const [scopeNotice, setScopeNotice] = useState<string | null>(null);
  const [scopePopoverOpen, setScopePopoverOpen] = useState(false);
  const [paperSearch, setPaperSearch] = useState("");
  const [openTurnSources, setOpenTurnSources] = useState<Record<string, boolean>>({});
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingSource, setEditingSource] = useState<"header" | "sidebar" | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [savingTitle, setSavingTitle] = useState(false);

  // Inline center PDF preview — hidden by default so chat fills workspace; expands on citation/paper click!
  const [pdfPreview, setPdfPreview] = useState<ActivePdfPreview | null>(null);

  // Composer & AI Chat state
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"auto" | "fast" | "agentic">("auto");
  const [reasoningMode, setReasoningMode] = useState<"grounded" | "exploratory">("grounded");
  const [selectedModel, setSelectedModel] = useSelectedLlmModel();
  const [thinkingDepth, setThinkingDepth] = useThinkingDepth();
  const [sending, setSending] = useState(false);
  const [activeMethodology, setActiveMethodology] = useState<MethodologyPublic | null>(null);
  const [savedNoteIds, setSavedNoteIds] = useState<Record<string, boolean>>({});
  const [selectingForNote, setSelectingForNote] = useState(false);
  const [selectedTurnIds, setSelectedTurnIds] = useState<string[]>([]);
  const [targetNoteId, setTargetNoteId] = useState<string>("__new__");
  const [savingBatch, setSavingBatch] = useState(false);
  const [noteNotice, setNoteNotice] = useState<string | null>(null);
  const [showMemoryModal, setShowMemoryModal] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const chatScrollRef = useRef<HTMLDivElement>(null);
  const scopePopoverRef = useRef<HTMLDivElement>(null);
  const activeSession = allSessions.find((s) => s.id === sessionId) ?? null;

  const leftSidebar = useResizableWidth({
    storageKey: "paperlens.chat.leftWidth",
    defaultWidth: 264,
    minWidth: 210,
    maxWidth: 420,
    side: "left",
  });
  const rightChatPanel = useResizableWidth({
    storageKey: "paperlens.chat.aiPanelWidth",
    defaultWidth: 460,
    minWidth: 360,
    maxWidth: 740,
    side: "right",
  });

  // Close scope popover on outside click / Escape
  useEffect(() => {
    if (!scopePopoverOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (scopePopoverRef.current && !scopePopoverRef.current.contains(e.target as Node)) {
        setScopePopoverOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setScopePopoverOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [scopePopoverOpen]);

  const [activeMention, setActiveMention] = useState<ActiveMention | null>(null);
  const [mentionIdx, setMentionIdx] = useState(0);

  const { data: existingNotes = [] } = useQuery({
    queryKey: ["notes"],
    queryFn: () => api.listNotes(),
  });

  const { data: multiMethodologies = [] } = useQuery({
    queryKey: ["methodologies", "all"],
    queryFn: () => api.listMethodologies("all"),
  });

  const mentionCandidates = activeMention
    ? filterMentionCandidates(multiMethodologies, activeMention.query)
    : [];

  const filteredPickerPapers = useMemo(() => {
    const q = paperSearch.trim().toLowerCase();
    if (!q) return papers;
    return papers.filter(
      (p) =>
        (p.title || "").toLowerCase().includes(q) ||
        p.filename.toLowerCase().includes(q) ||
        (p.authors ?? []).some((a) => a.toLowerCase().includes(q))
    );
  }, [papers, paperSearch]);

  const handlePickMention = (m: MethodologyPublic) => {
    if (!activeMention) return;
    const nextVal = applyMentionToInput(input, activeMention, m);
    setInput(nextVal);
    setActiveMethodology(m);
    if (isExploratoryMethodology(m.id)) {
      setReasoningMode("exploratory");
    }
    setActiveMention(null);
    setMentionIdx(0);
    window.setTimeout(() => inputRef.current?.focus(), 0);
  };

  // Pre-fill methodology if navigated from MethodologiesPage
  const appliedRouteMethodRef = useRef<string | null>(null);
  useEffect(() => {
    const targetMethodId = (location.state as { methodologyId?: string } | null)?.methodologyId;
    if (!targetMethodId || appliedRouteMethodRef.current === targetMethodId) return;
    const found = multiMethodologies.find((m) => m.id === targetMethodId);
    if (!found) return;
    appliedRouteMethodRef.current = targetMethodId;
    setActiveMethodology(found);
    if (isExploratoryMethodology(found.id)) {
      setReasoningMode("exploratory");
    }
    setInput(formatMethodologyPrompt(found));
    window.setTimeout(() => inputRef.current?.focus(), 0);
  }, [location.state, multiMethodologies]);

  const handleSaveAsNote = async (turn: ChatTurn) => {
    if (!turn.content || savedNoteIds[turn.id]) return;
    await api.createNote({
      paper_id: selectedIds.length === 1 ? selectedIds[0] : null,
      source_type: "qa",
      content_md: appendMediaMarkdownForNote(turn.content, turn.citations),
      source_ref: { citations: turn.citations },
      tags: ["跨篇研究"],
    });
    setSavedNoteIds((prev) => ({ ...prev, [turn.id]: true }));
    setNoteNotice("已保存为研究笔记");
    queryClient.invalidateQueries({ queryKey: ["notes"] });
  };

  const toggleSelectTurn = (id: string) => {
    setSelectedTurnIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleSaveSelectedToNote = async () => {
    const picked = turns.filter(
      (t) => selectedTurnIds.includes(t.id) && t.content.trim() && t.status !== "streaming"
    );
    if (picked.length === 0) return;
    setSavingBatch(true);
    try {
      const target =
        targetNoteId !== "__new__" ? existingNotes.find((n) => n.id === targetNoteId) : undefined;
      if (target) {
        const ref = (target.source_ref ?? {}) as Record<string, unknown>;
        const existingCits = Array.isArray(ref.citations) ? (ref.citations as CitationItem[]) : [];
        const merged = mergeChatItemsIntoNote(picked, {
          content_md: target.content_md,
          citations: existingCits,
        });
        await api.updateNote(target.id, {
          content_md: merged.content_md,
          source_ref: { citations: merged.citations },
        });
        setNoteNotice(`已将 ${picked.length} 条对话追加到笔记`);
      } else {
        const merged = mergeChatItemsIntoNote(picked);
        await api.createNote({
          paper_id: selectedIds.length === 1 ? selectedIds[0] : null,
          source_type: "qa",
          content_md: merged.content_md,
          source_ref: { citations: merged.citations },
          tags: ["跨篇研究"],
        });
        setNoteNotice(`已将 ${picked.length} 条对话存为新笔记`);
      }
      setSelectedTurnIds([]);
      setSelectingForNote(false);
      queryClient.invalidateQueries({ queryKey: ["notes"] });
    } finally {
      setSavingBatch(false);
    }
  };

  // Switch session cleanly with strict isolation of scope, turns, and inline PDF state
  const selectSession = useCallback(async (sess: ChatSessionPublic) => {
    setSessionId(sess.id);
    setScopeMode(sess.scope_type === "library" ? "library" : "custom");
    setSelectedIds(sess.scope_ids ?? []);
    setScopeNotice(null);
    setScopePopoverOpen(false);
    setSelectingForNote(false);
    setSelectedTurnIds([]);
    setOpenTurnSources({});
    setEditingSessionId(null);
    setEditingSource(null);
    setPdfPreview(null);
    setLoadingSession(true);
    try {
      const msgs = await api.listChatMessages(sess.id);
      setTurns(msgs.map(mapStoredTurn));
    } catch {
      setTurns([]);
    } finally {
      setLoadingSession(false);
    }
  }, []);

  // Auto-open returned session (if navigated back from ReaderPage) or latest session
  const [initialized, setInitialized] = useState(false);
  useEffect(() => {
    if (initialized || allSessions.length === 0) return;
    setInitialized(true);
    const stateSessionId = (location.state as { sessionId?: string } | null)?.sessionId;
    const preferred =
      (stateSessionId ? allSessions.find((s) => s.id === stateSessionId) : undefined) ??
      allSessions.find((s) => s.scope_type !== "paper") ??
      allSessions[0];
    if (preferred) {
      selectSession(preferred);
    }
  }, [allSessions, initialized, location.state, selectSession]);

  const handleNewSession = () => {
    if (sending) return;
    setSessionId(null);
    setScopeMode("custom");
    setSelectedIds([]);
    setTurns([]);
    setOpenTurnSources({});
    setPdfPreview(null);
    setScopeNotice(null);
    setScopePopoverOpen(true);
  };

  const handleDeleteSession = async (id: string) => {
    if (sending) return;
    await api.deleteChatSession(id);
    queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
    if (editingSessionId === id) {
      setEditingSessionId(null);
      setEditingSource(null);
      setEditingTitle("");
    }
    if (sessionId === id) {
      setSessionId(null);
      setSelectedIds([]);
      setTurns([]);
      setOpenTurnSources({});
      setPdfPreview(null);
    }
  };

  const startRenameSession = (sess: ChatSessionPublic, source: "header" | "sidebar") => {
    setEditingSessionId(sess.id);
    setEditingSource(source);
    setEditingTitle(sess.title || "");
  };

  const cancelRenameSession = () => {
    setEditingSessionId(null);
    setEditingSource(null);
    setEditingTitle("");
  };

  const commitRenameSession = async (sess: ChatSessionPublic) => {
    if (savingTitle) return;
    const trimmed = editingTitle.trim();
    const prevTitle = (sess.title || "").trim();
    if (!trimmed || trimmed === prevTitle) {
      cancelRenameSession();
      return;
    }
    setSavingTitle(true);
    try {
      await api.updateChatSession(sess.id, { title: trimmed });
      await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
    } finally {
      setSavingTitle(false);
      cancelRenameSession();
    }
  };

  // Persist mid-session paper scope changes immediately to the active session
  const persistScopeUpdate = async (
    nextMode: "custom" | "library",
    nextIds: string[],
    feedbackText: string
  ) => {
    setScopeMode(nextMode);
    setSelectedIds(nextIds);
    if (!sessionId) return;
    setUpdatingScope(true);
    try {
      await api.updateChatSession(sessionId, {
        scope_type: nextMode,
        scope_ids: nextMode === "library" ? [] : nextIds,
      });
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      setScopeNotice(feedbackText);
      window.setTimeout(() => setScopeNotice(null), 2400);
    } finally {
      setUpdatingScope(false);
    }
  };

  const handleTogglePaperInSession = async (paperId: string) => {
    if (sending || updatingScope) return;
    const exists = selectedIds.includes(paperId);
    const nextIds = exists
      ? selectedIds.filter((x) => x !== paperId)
      : [...selectedIds, paperId];
    await persistScopeUpdate(
      "custom",
      nextIds,
      exists ? "已从当前会话移除" : "已加入当前会话"
    );
  };

  const handleSwitchScopeMode = async (nextMode: "custom" | "library") => {
    if (sending || updatingScope || nextMode === scopeMode) return;
    await persistScopeUpdate(
      nextMode,
      selectedIds,
      nextMode === "library" ? "已切换为全库检索" : "已切换为指定文献"
    );
  };

  // Clicking any citation opens the PDF right in the center pane while keeping AI Chat anchored on the right!
  const handleLocateCitation = (cit: CitationItem) => {
    setScopePopoverOpen(false);
    setPdfPreview({ paperId: cit.paper_id, citation: cit });
  };

  const handlePreviewPaper = (paperId: string) => {
    setScopePopoverOpen(false);
    setPdfPreview({ paperId, citation: null });
  };

  const handleSend = async (opts?: {
    customContent?: string;
    methodologyId?: string;
    overrideMode?: "auto" | "fast" | "agentic";
  }) => {
    const q = (opts?.customContent ?? input).trim();
    if (!q || sending) return;
    const usedMethodologyId = opts?.methodologyId ?? activeMethodology?.id;
    const effectiveMode =
      opts?.overrideMode ??
      (mode === "auto" && activeMethodology ? activeMethodology.recommended_mode : mode);
    if (!opts?.customContent) {
      setInput("");
      setActiveMethodology(null);
    }
    setSending(true);
    const effectiveScopeType: "custom" | "library" =
      scopeMode === "library" ? "library" : selectedIds.length > 0 ? "custom" : "library";
    const effectiveScopeIds = effectiveScopeType === "custom" ? selectedIds : [];
    const asstId = `a-${Date.now()}`;
    setTurns((prev) => [
      ...prev,
      {
        id: `u-${Date.now()}`,
        role: "user",
        content: q,
        status: "complete",
        citations: [],
        verdicts: [],
        stepsCount: 0,
      },
      {
        id: asstId,
        role: "assistant",
        content: "",
        status: "streaming",
        citations: [],
        verdicts: [],
        stepsCount: 0,
      },
    ]);

    try {
      let sid = sessionId;
      if (!sid) {
        const s = await api.createChatSession({
          title: q.slice(0, 30),
          scope_type: effectiveScopeType,
          scope_ids: effectiveScopeIds,
        });
        sid = s.id;
        setSessionId(sid);
        setScopeMode(effectiveScopeType);
        setSelectedIds(effectiveScopeIds);
        queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }
      await api.streamChatMessage(
        sid,
        {
          content: q,
          mode: effectiveMode,
          reasoning_mode: reasoningMode,
          methodology_id: usedMethodologyId,
          provider_id: selectedModel?.providerId,
          model: selectedModel?.model,
          thinking_depth: thinkingDepth,
        },
        (ev, data) => {
          setTurns((prev) =>
            prev.map((t) => {
              if (t.id !== asstId) return t;
              if (ev === "query_rewritten") {
                return { ...t, rewrittenQuery: String(data.rewritten ?? "") };
              }
              if (ev === "methodology_selected") {
                return {
                  ...t,
                  appliedMethodology: {
                    id: String(data.id ?? ""),
                    name: String(data.name ?? ""),
                    source: String(data.source ?? "auto"),
                  },
                };
              }
              if (ev === "thinking") {
                return { ...t, thinkingText: (t.thinkingText ?? "") + String(data.text ?? "") };
              }
              if (ev === "token") return { ...t, content: t.content + String(data.text ?? "") };
              if (ev === "agent_step") return { ...t, stepsCount: t.stepsCount + 1 };
              if (ev === "citations") {
                const cits = (data.citations as CitationItem[]) ?? [];
                return { ...t, citations: cits };
              }
              if (ev === "verification") {
                return { ...t, verdicts: (data.verdicts as SentenceVerdictItem[]) ?? [] };
              }
              if (ev === "refusal") {
                return { ...t, status: "complete", content: String(data.reason ?? "") };
              }
              if (ev === "done") {
                if (data.memory_updated) {
                  queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
                }
                return {
                  ...t,
                  status: "complete",
                  modelName: typeof data.model === "string" ? data.model : t.modelName,
                };
              }
              return t;
            })
          );
        }
      );
      setTurns((prev) =>
        prev.map((t) =>
          t.id === asstId && t.status === "streaming"
            ? { ...t, status: "complete", content: t.content || "本次未生成有效回答，请重试。" }
            : t
        )
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "回答生成失败，请稍后重试。";
      setTurns((prev) =>
        prev.map((t) =>
          t.id === asstId ? { ...t, status: "error", content: t.content || msg } : t
        )
      );
    } finally {
      setSending(false);
    }
  };

  const boundPapers = useMemo(
    () =>
      selectedIds
        .map((id) => paperMap.get(id))
        .filter((p): p is NonNullable<typeof p> => Boolean(p)),
    [paperMap, selectedIds]
  );

  const isSplitPdfOpen = Boolean(pdfPreview);

  return (
    <div className="h-full flex bg-paper">
      {/* LEFT: Isolated Research Sessions List */}
      <aside
        style={{ width: leftSidebar.width }}
        className="border-r border-rule/80 bg-sheet flex flex-col shrink-0"
      >
        <div className="p-3.5 border-b border-rule/80 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <h1 className="text-[14.5px] font-bold tracking-tight text-ink whitespace-nowrap">
              研究会话（{allSessions.length}）
            </h1>
            <button
              type="button"
              disabled={sending}
              onClick={handleNewSession}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg saas-brand-gradient hover:brightness-105 text-white text-xs font-semibold shadow-btn-primary whitespace-nowrap transition-all disabled:opacity-40"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>新建</span>
            </button>
          </div>
          <p className="text-[11px] text-ink-2 leading-relaxed">
            每个会话独立隔离上下文，并可随时增减该会话的文献范围。
          </p>
        </div>

        <div className="flex-1 overflow-y-auto p-2.5 space-y-1.5">
          {!sessionId && (
            <div className="flex items-center gap-2 px-3 py-2.5 rounded-xl border border-accent/40 bg-accent-soft/75 text-accent text-xs font-medium">
              <Sparkles className="w-3.5 h-3.5 shrink-0" />
              <div className="flex-1 min-w-0">
                <div className="truncate">新建会话草稿</div>
                <div className="text-[10.5px] text-accent/80 mt-0.5">
                  {scopeMode === "library"
                    ? "全库检索"
                    : selectedIds.length > 0
                      ? `已选 ${selectedIds.length} 篇文献`
                      : "点击顶部文献范围选择论文"}
                </div>
              </div>
            </div>
          )}

          {allSessions.length === 0 ? (
            <p className="text-xs text-ink-2 text-center py-8">暂无历史研究会话</p>
          ) : (
            allSessions.map((s) => {
              const active = s.id === sessionId;
              const scopeLabel =
                s.scope_type === "library"
                  ? "全库检索"
                  : s.scope_type === "paper"
                    ? "单篇精读"
                    : `${s.scope_ids?.length || 0} 篇文献`;
              return (
                <div
                  key={s.id}
                  onClick={() => selectSession(s)}
                  className={`group flex items-start gap-2 px-3 py-2.5 rounded-xl border text-xs cursor-pointer transition-all ${
                    active
                      ? "border-accent/45 bg-accent-soft/75 text-accent shadow-[0_2px_8px_rgba(59,91,255,0.08)]"
                      : "border-transparent hover:bg-paper text-ink"
                  }`}
                >
                  <MessageSquare className="w-3.5 h-3.5 mt-0.5 shrink-0 opacity-75" />
                  <div className="flex-1 min-w-0">
                    {editingSessionId === s.id && editingSource === "sidebar" ? (
                      <input
                        autoFocus
                        value={editingTitle}
                        disabled={savingTitle}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onBlur={() => commitRenameSession(s)}
                        onKeyDown={(e) => {
                          e.stopPropagation();
                          if (e.key === "Enter") {
                            e.preventDefault();
                            commitRenameSession(s);
                          } else if (e.key === "Escape") {
                            e.preventDefault();
                            cancelRenameSession();
                          }
                        }}
                        aria-label="编辑会话标题"
                        className="w-full px-2 py-0.5 text-xs font-semibold text-ink bg-sheet border border-accent rounded-md focus:outline-none focus:ring-2 focus:ring-accent/20"
                      />
                    ) : (
                      <div className="truncate font-semibold">{s.title || "未命名会话"}</div>
                    )}
                    <div className="mt-1 flex items-center gap-1.5">
                      <span className="px-1.5 py-0.5 rounded-full bg-paper/90 border border-rule/70 text-[10px] text-ink-2 whitespace-nowrap">
                        {scopeLabel}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-all shrink-0">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        startRenameSession(s, "sidebar");
                      }}
                      title="重命名会话"
                      aria-label="重命名会话"
                      className="p-1 text-ink-2 hover:text-accent rounded-md hover:bg-accent-soft/70 transition-all"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDeleteSession(s.id);
                      }}
                      title="删除会话"
                      aria-label="删除会话"
                      className="p-1 text-ink-2 hover:text-unsupported rounded-md hover:bg-red-50/70 transition-all"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </aside>

      <ResizeHandle
        onMouseDown={leftSidebar.onMouseDown}
        onDoubleClick={leftSidebar.onDoubleClick}
        isDragging={leftSidebar.isDragging}
        label="拖动调整研究会话侧边栏宽度（双击恢复默认）"
      />

      {/* CENTER (On-Demand): Expands with PDF viewer ONLY when user clicks a citation or paper! */}
      {pdfPreview && (
        <>
          <InlinePdfPreviewPane
            paperId={pdfPreview.paperId}
            citation={pdfPreview.citation}
            sessionId={sessionId}
            onClose={() => setPdfPreview(null)}
          />
          <ResizeHandle
            onMouseDown={rightChatPanel.onMouseDown}
            onDoubleClick={rightChatPanel.onDoubleClick}
            isDragging={rightChatPanel.isDragging}
            label="拖动调整右侧 AI 研究对话宽度（双击恢复默认）"
          />
        </>
      )}

      {/* RIGHT / MAIN: Full-width during normal chat; anchored on right when PDF preview is open! */}
      <section
        style={isSplitPdfOpen ? { width: rightChatPanel.width } : undefined}
        className={`${
          isSplitPdfOpen
            ? "border-l border-rule/90 shrink-0"
            : "flex-1 min-w-0"
        } bg-sheet flex flex-col`}
      >
        <header className="h-14 px-5 border-b border-rule/80 bg-sheet flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-7 h-7 rounded-lg bg-accent-soft text-accent flex items-center justify-center shrink-0">
              <Sparkles className="w-3.5 h-3.5" />
            </div>
            <div className="min-w-0">
              {activeSession && editingSessionId === activeSession.id && editingSource === "header" ? (
                <input
                  autoFocus
                  value={editingTitle}
                  disabled={savingTitle}
                  onChange={(e) => setEditingTitle(e.target.value)}
                  onBlur={() => commitRenameSession(activeSession)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      commitRenameSession(activeSession);
                    } else if (e.key === "Escape") {
                      e.preventDefault();
                      cancelRenameSession();
                    }
                  }}
                  aria-label="编辑当前会话标题"
                  className="w-[260px] max-w-[40vw] px-2.5 py-1 text-[14px] font-bold text-ink bg-paper border border-accent rounded-lg focus:outline-none focus:ring-2 focus:ring-accent/20"
                />
              ) : activeSession ? (
                <button
                  type="button"
                  onClick={() => startRenameSession(activeSession, "header")}
                  title="点击编辑会话标题"
                  className="group inline-flex items-center gap-1.5 max-w-full text-left rounded-lg px-1.5 py-0.5 -mx-1.5 hover:bg-paper transition-colors"
                >
                  <h2 className="text-[14px] font-bold text-ink truncate">
                    {activeSession.title || "AI 研究对话"}
                  </h2>
                  <Pencil className="w-3 h-3 text-ink-2/70 opacity-0 group-hover:opacity-100 shrink-0 transition-opacity" />
                </button>
              ) : (
                <h2 className="text-[14px] font-bold text-ink truncate">新建研究会话</h2>
              )}
            </div>

            {/* Compact Session Literature Scope Popover Trigger */}
            <div ref={scopePopoverRef} className="relative shrink-0">
              <button
                type="button"
                onClick={() => setScopePopoverOpen((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs font-medium whitespace-nowrap transition-all ${
                  scopePopoverOpen
                    ? "border-accent bg-accent-soft text-accent"
                    : "border-rule bg-paper/70 text-ink hover:border-accent/45 hover:text-accent"
                }`}
                title="查看或中途调整当前会话的文献范围"
              >
                <Library className="w-3.5 h-3.5 shrink-0 text-accent" />
                <span>
                  {scopeMode === "library"
                    ? `全库（${papers.length} 篇）`
                    : `${selectedIds.length} 篇文献`}
                </span>
                <ChevronDown className="w-3 h-3 opacity-70" />
              </button>

              {scopePopoverOpen && (
                <div className="absolute left-0 top-full mt-2 z-50 w-[380px] max-w-[90vw] rounded-2xl border border-rule/90 bg-sheet shadow-elevated p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-ink">当前会话文献范围</span>
                    <div className="inline-flex items-center p-0.5 rounded-lg bg-paper border border-rule/80 text-[11px]">
                      <button
                        type="button"
                        disabled={updatingScope || sending}
                        onClick={() => handleSwitchScopeMode("custom")}
                        className={`px-2 py-0.5 rounded-md font-medium whitespace-nowrap transition-all ${
                          scopeMode === "custom"
                            ? "bg-sheet text-accent shadow-sm"
                            : "text-ink-2 hover:text-ink"
                        }`}
                      >
                        指定文献
                      </button>
                      <button
                        type="button"
                        disabled={updatingScope || sending}
                        onClick={() => handleSwitchScopeMode("library")}
                        className={`px-2 py-0.5 rounded-md font-medium whitespace-nowrap transition-all ${
                          scopeMode === "library"
                            ? "bg-sheet text-accent shadow-sm"
                            : "text-ink-2 hover:text-ink"
                        }`}
                      >
                        全库检索
                      </button>
                    </div>
                  </div>

                  {scopeMode === "custom" && boundPapers.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-medium text-ink-2">
                        已纳入本会话（点击可预览原文）
                      </div>
                      <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
                        {boundPapers.map((p) => (
                          <span
                            key={p.id}
                            className="inline-flex items-center gap-1 pl-2 pr-1 py-1 rounded-lg bg-accent-soft/80 border border-accent/25 text-[11px] text-accent max-w-full"
                          >
                            <button
                              type="button"
                              onClick={() => handlePreviewPaper(p.id)}
                              className="inline-flex items-center gap-1 truncate max-w-[240px] hover:underline font-medium"
                              title="在左侧展开预览该论文 PDF"
                            >
                              <FileText className="w-3 h-3 shrink-0" />
                              <span className="truncate">{p.title || p.filename}</span>
                            </button>
                            <button
                              type="button"
                              disabled={updatingScope || sending}
                              onClick={() => handleTogglePaperInSession(p.id)}
                              className="p-0.5 rounded hover:bg-accent/15 shrink-0"
                              title="移出本会话"
                            >
                              <X className="w-3 h-3" />
                            </button>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-ink-2 absolute left-2.5 top-1/2 -translate-y-1/2" />
                    <input
                      value={paperSearch}
                      onChange={(e) => setPaperSearch(e.target.value)}
                      placeholder="搜索论文标题或作者，勾选即可中途增减…"
                      className="w-full pl-8 pr-3 py-1.5 text-xs border border-rule rounded-xl bg-paper/60 focus:outline-none focus:bg-sheet focus:border-accent"
                    />
                  </div>

                  <div className="max-h-56 overflow-y-auto space-y-1 pr-0.5">
                    {filteredPickerPapers.length === 0 ? (
                      <p className="text-xs text-ink-2 text-center py-4">没有匹配的论文</p>
                    ) : (
                      filteredPickerPapers.map((p) => {
                        const checked = scopeMode === "custom" && selectedIds.includes(p.id);
                        return (
                          <div
                            key={p.id}
                            className={`flex items-center gap-2 p-2 rounded-xl border text-xs transition-colors ${
                              checked
                                ? "border-accent/40 bg-accent-soft/60"
                                : "border-transparent hover:bg-paper"
                            }`}
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              disabled={updatingScope || sending}
                              onChange={() => handleTogglePaperInSession(p.id)}
                              className="accent-accent shrink-0 cursor-pointer"
                            />
                            <button
                              type="button"
                              onClick={() => handleTogglePaperInSession(p.id)}
                              className="flex-1 min-w-0 text-left"
                            >
                              <div className="font-medium text-ink truncate">
                                {p.title || p.filename}
                              </div>
                              <div className="text-[10.5px] text-ink-2 truncate">
                                {(p.authors ?? []).slice(0, 2).join(", ") || p.filename}
                                {p.year ? ` · ${p.year}` : ""}
                              </div>
                            </button>
                            <button
                              type="button"
                              onClick={() => handlePreviewPaper(p.id)}
                              title="展开预览 PDF"
                              className="p-1 rounded-md text-ink-2 hover:text-accent hover:bg-sheet shrink-0"
                            >
                              <ExternalLink className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              )}
            </div>

            {scopeNotice && (
              <span className="text-[11px] text-supported font-medium whitespace-nowrap">
                {scopeNotice}
              </span>
            )}
          </div>

          <div className="flex items-center gap-1.5 text-xs shrink-0">
            {turns.length > 0 && (
              <button
                type="button"
                disabled={sending}
                onClick={() => {
                  setSelectingForNote((v) => !v);
                  setSelectedTurnIds([]);
                }}
                title="勾选多条聊天记录存为笔记或追加到已有笔记"
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border whitespace-nowrap disabled:opacity-40 ${
                  selectingForNote
                    ? "border-accent bg-accent-soft text-accent font-medium"
                    : "border-rule bg-paper/60 text-ink-2 hover:text-accent hover:border-accent/40"
                }`}
              >
                <ListChecks className="w-3.5 h-3.5 shrink-0" />
                <span>选入笔记</span>
              </button>
            )}
            {activeSession && (
              <button
                type="button"
                disabled={sending}
                onClick={() => setShowMemoryModal(true)}
                title="查看/编辑会话记忆与钉选约束"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rule bg-paper/60 text-ink-2 hover:text-accent hover:border-accent/40 whitespace-nowrap disabled:opacity-40"
              >
                <Pin className="w-3.5 h-3.5 shrink-0" />
                <span>记忆</span>
              </button>
            )}
          </div>
        </header>

        {/* Scrollable Conversation Stream */}
        <div
          ref={chatScrollRef}
          className="flex-1 overflow-y-auto px-5 py-5 space-y-5 bg-paper/35"
        >
          <div className={`${isSplitPdfOpen ? "w-full" : "max-w-3xl mx-auto"} space-y-5`}>
            {loadingSession ? (
              <div className="py-16 text-center text-xs text-ink-2">正在加载会话记录…</div>
            ) : turns.length === 0 ? (
              <div className="my-12 max-w-md mx-auto p-7 rounded-2xl bg-sheet border border-rule/80 shadow-card text-center space-y-3">
                <div className="w-11 h-11 rounded-xl bg-accent-soft text-accent flex items-center justify-center mx-auto">
                  <Sparkles className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-ink">发起多篇对比与研究对话</h3>
                <p className="text-xs leading-relaxed text-ink-2">
                  点击顶部「文献范围」随时为本会话增减论文，输入框键入{" "}
                  <code className="px-1.5 py-0.5 rounded bg-paper border border-rule text-accent font-mono">
                    @
                  </code>{" "}
                  可触发方法论模板。点击回答中的任意引用角标，将在左侧原地展开对应 PDF 高亮页，无需跳离当前会话。
                </p>
                <button
                  type="button"
                  onClick={() => setScopePopoverOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-accent/30 bg-accent-soft text-accent text-xs font-semibold hover:bg-accent-soft-hover transition-colors"
                >
                  <Library className="w-3.5 h-3.5" />
                  <span>
                    {selectedIds.length > 0
                      ? `调整已选文献（${selectedIds.length} 篇）`
                      : "选择本会话文献范围"}
                  </span>
                </button>
              </div>
            ) : (
              turns.map((t) =>
                t.role === "user" ? (
                  <div key={t.id} className="flex items-start justify-end gap-2">
                    {selectingForNote && (
                      <input
                        type="checkbox"
                        checked={selectedTurnIds.includes(t.id)}
                        onChange={() => toggleSelectTurn(t.id)}
                        className="mt-2.5 accent-accent shrink-0"
                        aria-label="选择此条提问"
                      />
                    )}
                    <div className="max-w-[82%] px-4 py-2.5 rounded-2xl rounded-tr-sm saas-brand-gradient text-[13.5px] leading-relaxed text-white shadow-sm whitespace-pre-wrap break-words">
                      {t.content}
                    </div>
                  </div>
                ) : (
                  <div key={t.id} className="flex items-start justify-start gap-2">
                    {selectingForNote && t.status !== "streaming" && (
                      <input
                        type="checkbox"
                        checked={selectedTurnIds.includes(t.id)}
                        onChange={() => toggleSelectTurn(t.id)}
                        className="mt-3 accent-accent shrink-0"
                        aria-label="选择此条回答"
                      />
                    )}
                    <div className="w-full bg-sheet border border-rule/80 rounded-2xl rounded-tl-sm shadow-card p-4 space-y-2.5">
                      {t.appliedMethodology && (
                        <AppliedMethodologyBadge methodology={t.appliedMethodology} />
                      )}
                      {t.rewrittenQuery && <RewrittenQueryBanner query={t.rewrittenQuery} />}
                      {t.stepsCount > 0 && (
                        <div className="text-[11px] font-medium text-accent">
                          深度研究已执行 {t.stepsCount} 步学术工具调用
                        </div>
                      )}
                      {t.thinkingText && <ThinkingProcessBlock thinkingText={t.thinkingText} />}
                      {t.content ? (
                        <>
                          <MarkdownWithCitations
                            content={t.content}
                            citations={t.citations}
                            verdicts={t.verdicts}
                            onLocateCitation={handleLocateCitation}
                          />
                          {t.citations.length > 0 && (
                            <CitationMediaStrip
                              citations={t.citations}
                              onLocateCitation={handleLocateCitation}
                            />
                          )}
                        </>
                      ) : t.status === "streaming" ? (
                        <div className="text-xs text-ink-2">正在检索与综合证据…</div>
                      ) : (
                        <div className="text-xs text-ink-2">（本次未生成有效正文，请重试）</div>
                      )}

                      {/* Per-turn collapsible citation sources preview right at the end of this reply */}
                      {t.status === "complete" && t.citations.length > 0 && (
                        <div className="pt-2 border-t border-rule/60">
                          <button
                            type="button"
                            onClick={() =>
                              setOpenTurnSources((prev) => ({ ...prev, [t.id]: !prev[t.id] }))
                            }
                            className="inline-flex items-center gap-1 text-xs font-medium text-ink-2 hover:text-accent transition-colors"
                          >
                            {openTurnSources[t.id] ? (
                              <ChevronDown className="w-3.5 h-3.5" />
                            ) : (
                              <ChevronRight className="w-3.5 h-3.5" />
                            )}
                            <span>引用来源（{t.citations.length}）</span>
                          </button>
                          {openTurnSources[t.id] && (
                            <div className="mt-2 grid grid-cols-1 gap-2">
                              {t.citations.map((c) => {
                                const badge = getCitationBadgeMeta(c);
                                return (
                                  <div
                                    key={c.id}
                                    className="p-2.5 rounded-xl border border-rule/80 bg-paper/60 hover:border-accent/50 transition-colors text-xs space-y-1.5"
                                  >
                                    <div className="flex items-center justify-between gap-2">
                                      <button
                                        type="button"
                                        onClick={() => handleLocateCitation(c)}
                                        className="inline-flex items-center gap-1 font-semibold text-accent hover:underline text-left truncate"
                                      >
                                        <span className="truncate">
                                          [{c.id}] {c.paper_short} · 第 {(c.page_start ?? 0) + 1} 页
                                          {c.kind === "figure"
                                            ? " · 图"
                                            : c.kind === "table"
                                              ? " · 表"
                                              : ""}
                                        </span>
                                        <ExternalLink className="w-3 h-3 shrink-0" />
                                      </button>
                                      <span
                                        className={`px-1.5 py-0.5 rounded text-[10px] border font-medium shrink-0 ${badge.pillClass}`}
                                      >
                                        {badge.label}
                                      </span>
                                    </div>
                                    {(c.kind === "figure" || c.kind === "table") &&
                                      c.asset_block_id && (
                                        <PaperAssetImage
                                          paperId={c.paper_id}
                                          blockId={c.asset_block_id}
                                          compact
                                        />
                                      )}
                                    <p className="text-[11.5px] text-ink-2 leading-relaxed line-clamp-3">
                                      {c.snippet}
                                    </p>
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      )}

                      {t.status === "complete" && t.content && (
                        <div className="pt-2 border-t border-rule/60 flex items-center justify-between gap-2">
                          <span className="font-mono text-[10.5px] text-ink-2/80 truncate">
                            {t.modelName ? `模型：${t.modelName}` : ""}
                          </span>
                          <button
                            type="button"
                            onClick={() => handleSaveAsNote(t)}
                            disabled={savedNoteIds[t.id]}
                            className={`inline-flex items-center gap-1 text-[11px] shrink-0 ${savedNoteIds[t.id] ? "text-accent font-medium" : "text-ink-2 hover:text-accent"}`}
                            title="保存为双向锚定笔记（保留全部引用坐标）"
                          >
                            {savedNoteIds[t.id] ? (
                              <Check className="w-3.5 h-3.5" />
                            ) : (
                              <BookmarkPlus className="w-3.5 h-3.5" />
                            )}
                            <span>{savedNoteIds[t.id] ? "已存为笔记" : "存为笔记"}</span>
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                )
              )
            )}
          </div>
        </div>

        {noteNotice && (
          <div className="px-5 py-1.5 border-t border-accent/25 bg-accent-soft/80 flex items-center justify-between text-xs text-accent">
            <span>{noteNotice}</span>
            <div className="flex items-center gap-2.5">
              <Link to="/notes" className="font-medium underline">
                查看笔记
              </Link>
              <button type="button" onClick={() => setNoteNotice(null)} className="hover:text-ink">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        {selectingForNote && (
          <div className="px-5 py-2.5 border-t border-accent/30 bg-paper/90">
            <div
              className={`${isSplitPdfOpen ? "w-full" : "max-w-3xl mx-auto"} flex items-center gap-2 flex-wrap`}
            >
              <span className="text-xs text-ink font-medium">
                已选 {selectedTurnIds.length} 条记录
              </span>
              <select
                value={targetNoteId}
                onChange={(e) => setTargetNoteId(e.target.value)}
                className="flex-1 min-w-[160px] px-2.5 py-1 text-xs border border-rule rounded-lg bg-sheet text-ink"
              >
                <option value="__new__">存为新笔记</option>
                {existingNotes.map((n) => (
                  <option key={n.id} value={n.id}>
                    追加到：
                    {n.content_md.split("\n")[0]?.replace(/^#+\s*/, "").slice(0, 24) || "未命名笔记"}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={selectedTurnIds.length === 0 || savingBatch}
                onClick={handleSaveSelectedToNote}
                className="px-3 py-1 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium whitespace-nowrap disabled:opacity-40"
              >
                {savingBatch ? "保存中…" : "加入"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setSelectingForNote(false);
                  setSelectedTurnIds([]);
                }}
                className="px-2.5 py-1 rounded-lg border border-rule text-xs text-ink-2 hover:text-ink"
              >
                取消
              </button>
            </div>
          </div>
        )}

        {/* Composer */}
        <div className="px-4 py-3 border-t border-rule/80 bg-sheet shrink-0">
          <div className={`${isSplitPdfOpen ? "w-full" : "max-w-3xl mx-auto"} space-y-2`}>
            {activeMethodology && (
              <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border border-accent/30 bg-accent-soft/80 text-[11px] text-accent">
                <span className="truncate">
                  已套用：<strong>{activeMethodology.name}</strong>
                </span>
                <button
                  type="button"
                  onClick={() => setActiveMethodology(null)}
                  className="p-0.5 hover:text-ink shrink-0"
                  title="取消套用该方法论"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}
            {activeMention && mentionCandidates.length > 0 && (
              <MethodologyMentionPopover
                methodologies={mentionCandidates}
                query={activeMention.query}
                activeIndex={Math.min(mentionIdx, mentionCandidates.length - 1)}
                onHover={setMentionIdx}
                onSelect={handlePickMention}
              />
            )}
            <div className="border border-rule rounded-xl bg-paper/60 focus-within:border-accent focus-within:bg-sheet transition-colors">
              <textarea
                ref={inputRef}
                rows={3}
                value={input}
                onChange={(e) => {
                  const val = e.target.value;
                  setInput(val);
                  const nextM = extractMentionAtCursor(val, e.target.selectionStart ?? val.length);
                  setActiveMention(nextM);
                  setMentionIdx(0);
                }}
                onKeyDown={(e) => {
                  if (
                    activeMention &&
                    handleMentionKeyDown(
                      e,
                      mentionCandidates,
                      mentionIdx,
                      setMentionIdx,
                      handlePickMention,
                      () => setActiveMention(null)
                    )
                  ) {
                    return;
                  }
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSend();
                  }
                }}
                placeholder="输入跨篇研究问题… 输入 @ 触发方法论模板（Enter 发送，Shift+Enter 换行）"
                className="w-full px-3 pt-2.5 pb-1.5 bg-transparent text-[13.5px] leading-relaxed text-ink resize-none focus:outline-none placeholder:text-slate-400"
              />
              <div className="px-2.5 py-1.5 border-t border-rule/60 flex flex-wrap items-center justify-between gap-1.5">
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <div className="inline-flex items-center p-0.5 rounded-md bg-slate-200/60 text-[11px] shrink-0">
                    {(
                      [
                        ["auto", "自动"],
                        ["fast", "快速"],
                        ["agentic", "深度"],
                      ] as const
                    ).map(([mKey, mLabel]) => (
                      <button
                        key={mKey}
                        type="button"
                        onClick={() => setMode(mKey)}
                        className={`px-2 py-0.5 rounded-[5px] whitespace-nowrap transition-all ${
                          mode === mKey
                            ? "bg-sheet text-accent font-semibold shadow-sm"
                            : "text-ink-2 hover:text-ink"
                        }`}
                      >
                        {mLabel}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setReasoningMode((r) => (r === "grounded" ? "exploratory" : "grounded"))
                    }
                    title={
                      reasoningMode === "exploratory"
                        ? "思辨推演已开启：保留原文 [n] 锚点，同时允许发散批判与研究推演"
                        : "严格溯源模式：点击可切换为思辨推演模式"
                    }
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] whitespace-nowrap shrink-0 transition-colors ${
                      reasoningMode === "exploratory"
                        ? "border-[#e6c396] bg-[#fdf3e7] text-[#9a5b13] font-medium"
                        : "border-rule bg-sheet text-ink-2 hover:text-ink hover:border-slate-300"
                    }`}
                  >
                    <Sparkles className="w-3 h-3 shrink-0" />
                    <span>{reasoningMode === "exploratory" ? "思辨" : "溯源"}</span>
                  </button>
                  <ModelSelector
                    value={selectedModel}
                    onChange={setSelectedModel}
                    disabled={sending}
                    placement="top"
                    compact
                  />
                  <ThinkingDepthSelector
                    value={thinkingDepth}
                    onChange={setThinkingDepth}
                    disabled={sending}
                    placement="top"
                    compact
                  />
                </div>
                <button
                  type="button"
                  disabled={sending || !input.trim()}
                  onClick={() => handleSend()}
                  className="ml-auto inline-flex items-center gap-1 px-3.5 py-1.5 rounded-lg saas-brand-gradient hover:brightness-105 text-white text-xs font-semibold whitespace-nowrap shrink-0 shadow-btn-primary transition-all disabled:opacity-40"
                >
                  <Send className="w-3 h-3 shrink-0" />
                  <span>发送</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      {showMemoryModal && activeSession && (
        <SessionMemoryModal
          session={activeSession}
          onUpdated={() => queryClient.invalidateQueries({ queryKey: ["chat-sessions"] })}
          onClose={() => setShowMemoryModal(false)}
        />
      )}
    </div>
  );
}
