import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookmarkPlus, Check, ListChecks, Plus, Pin, Send, Sparkles, Trash2, MessageSquare, X } from "lucide-react";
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
import { MarkdownWithCitations } from "@/components/MarkdownWithCitations";
import { MethodologyBar, formatMethodologyPrompt } from "@/components/MethodologyBar";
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
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();

  const { data: papersData } = useQuery({
    queryKey: ["papers", { page_size: 100 }],
    queryFn: () => api.listPapers({ page_size: 100 }),
  });
  const papers = papersData?.items ?? [];

  const { data: rawSessions = [] } = useQuery({
    queryKey: ["chat-sessions"],
    queryFn: api.listChatSessions,
  });
  const allSessions = rawSessions.filter((s) => s.scope_type !== "notes");

  const [leftTab, setLeftTab] = useState<"sessions" | "scope">("sessions");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [loadingSession, setLoadingSession] = useState(false);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"auto" | "fast" | "agentic">("auto");
  const [reasoningMode, setReasoningMode] = useState<"grounded" | "exploratory">("grounded");
  const [selectedModel, setSelectedModel] = useSelectedLlmModel();
  const [thinkingDepth, setThinkingDepth] = useThinkingDepth();
  const [sending, setSending] = useState(false);
  const [activeCitations, setActiveCitations] = useState<CitationItem[]>([]);
  const [activeMethodology, setActiveMethodology] = useState<MethodologyPublic | null>(null);
  const [savedNoteIds, setSavedNoteIds] = useState<Record<string, boolean>>({});
  const [selectingForNote, setSelectingForNote] = useState(false);
  const [selectedTurnIds, setSelectedTurnIds] = useState<string[]>([]);
  const [targetNoteId, setTargetNoteId] = useState<string>("__new__");
  const [savingBatch, setSavingBatch] = useState(false);
  const [noteNotice, setNoteNotice] = useState<string | null>(null);
  const [showMemoryModal, setShowMemoryModal] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const activeSession = allSessions.find((s) => s.id === sessionId) ?? null;
  const leftSidebar = useResizableWidth({
    storageKey: "paperlens.chat.leftWidth",
    defaultWidth: 272,
    minWidth: 210,
    maxWidth: 480,
    side: "left",
  });
  const rightSidebar = useResizableWidth({
    storageKey: "paperlens.chat.rightWidth",
    defaultWidth: 320,
    minWidth: 240,
    maxWidth: 520,
    side: "right",
  });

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

  const selectSession = useCallback(async (sess: ChatSessionPublic) => {
    setSessionId(sess.id);
    setSelectedIds(sess.scope_ids ?? []);
    setLoadingSession(true);
    try {
      const msgs = await api.listChatMessages(sess.id);
      const mapped = msgs.map(mapStoredTurn);
      setTurns(mapped);
      const lastWithCits = [...mapped].reverse().find((t) => t.citations.length > 0);
      setActiveCitations(lastWithCits?.citations ?? []);
    } catch {
      setTurns([]);
      setActiveCitations([]);
    } finally {
      setLoadingSession(false);
    }
  }, []);

  // Auto-open the returned session (if navigated back from ReaderPage) or latest session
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
    setTurns([]);
    setActiveCitations([]);
    setLeftTab("scope");
  };

  const handleDeleteSession = async (id: string) => {
    if (sending) return;
    await api.deleteChatSession(id);
    queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
    if (sessionId === id) {
      setSessionId(null);
      setTurns([]);
      setActiveCitations([]);
    }
  };

  const togglePaper = (id: string) => {
    setSessionId(null);
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleLocateCitation = (cit: CitationItem) => {
    navigate(`/papers/${cit.paper_id}`, {
      state: { highlightCitation: cit, fromChat: true, fromSessionId: sessionId },
    });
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
    const scopeIds = selectedIds.length > 0 ? selectedIds : papers.slice(0, 5).map((p) => p.id);
    const asstId = `a-${Date.now()}`;
    setTurns((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: "user", content: q, status: "complete", citations: [], verdicts: [], stepsCount: 0 },
      { id: asstId, role: "assistant", content: "", status: "streaming", citations: [], verdicts: [], stepsCount: 0 },
    ]);

    try {
      let sid = sessionId;
      if (!sid) {
        const s = await api.createChatSession({
          title: q.slice(0, 30),
          scope_type: scopeIds.length > 0 ? "custom" : "library",
          scope_ids: scopeIds,
        });
        sid = s.id;
        setSessionId(sid);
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
                setActiveCitations(cits);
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

  return (
    <div className="h-full flex bg-paper">
      {/* Left: Sessions & Scope selector */}
      <aside
        style={{ width: leftSidebar.width }}
        className="border-r border-rule/90 bg-sheet flex flex-col shrink-0"
      >
        <div className="p-2.5 border-b border-rule/80">
          <div className="grid grid-cols-2 gap-1 p-1 rounded-lg bg-paper border border-rule/60">
            <button
              type="button"
              onClick={() => setLeftTab("sessions")}
              className={`py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-all ${
                leftTab === "sessions"
                  ? "bg-sheet text-accent shadow-sm"
                  : "text-ink-2 hover:text-ink"
              }`}
            >
              历史会话（{allSessions.length}）
            </button>
            <button
              type="button"
              onClick={() => setLeftTab("scope")}
              className={`py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-all ${
                leftTab === "scope"
                  ? "bg-sheet text-accent shadow-sm"
                  : "text-ink-2 hover:text-ink"
              }`}
            >
              文献范围
            </button>
          </div>
        </div>

        {leftTab === "sessions" ? (
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            <button
              type="button"
              onClick={handleNewSession}
              className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg saas-brand-gradient hover:brightness-105 text-white text-xs font-medium shadow-btn-primary transition-all"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>新建对话</span>
            </button>
            {allSessions.length === 0 ? (
              <p className="text-xs text-ink-2 text-center py-6">暂无历史会话</p>
            ) : (
              <div className="space-y-1">
                {allSessions.map((s) => {
                  const active = s.id === sessionId;
                  return (
                    <div
                      key={s.id}
                      className={`group flex items-center gap-1.5 px-2.5 py-2 rounded-[6px] border text-xs cursor-pointer transition-colors ${
                        active
                          ? "border-accent/40 bg-accent-soft text-accent"
                          : "border-transparent hover:bg-paper text-ink"
                      }`}
                      onClick={() => selectSession(s)}
                    >
                      <MessageSquare className="w-3.5 h-3.5 shrink-0 opacity-70" />
                      <div className="flex-1 min-w-0">
                        <div className="truncate font-medium">{s.title || "未命名会话"}</div>
                        <div className="text-[11px] text-ink-2">
                          {s.scope_type === "paper" ? "单篇" : `${s.scope_ids?.length || 0} 篇`}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteSession(s.id);
                        }}
                        title="删除会话"
                        className="p-1 text-ink-2 hover:text-unsupported opacity-0 group-hover:opacity-100"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto p-3">
            <p className="text-xs text-ink-2 mb-2.5">不勾选时默认检索最近 5 篇论文</p>
            <div className="space-y-1.5">
              {papers.map((p) => (
                <label
                  key={p.id}
                  className="flex items-start gap-2 p-2 rounded-[6px] border border-rule bg-paper/40 cursor-pointer text-xs"
                >
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(p.id)}
                    onChange={() => togglePaper(p.id)}
                    className="mt-0.5"
                  />
                  <span className="line-clamp-2 text-ink">{p.title || p.filename}</span>
                </label>
              ))}
            </div>
          </div>
        )}
      </aside>

      <ResizeHandle
        onMouseDown={leftSidebar.onMouseDown}
        onDoubleClick={leftSidebar.onDoubleClick}
        isDragging={leftSidebar.isDragging}
        label="拖动调整历史对话侧边栏宽度（双击恢复默认）"
      />

      {/* Center: Conversation */}
      <section className="flex-1 flex flex-col min-w-0">
        <header className="h-14 px-6 border-b border-rule/90 bg-sheet shadow-[0_1px_4px_rgba(15,23,42,0.03)] flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <h1 className="text-sm font-semibold tracking-tight text-ink whitespace-nowrap">
              跨篇学术对话
            </h1>
            {turns.length >= 8 && (
              <span className="text-[11px] text-ink-2 bg-paper px-2 py-0.5 rounded-[4px] border border-rule whitespace-nowrap truncate">
                第 {Math.ceil(turns.length / 2)} 轮 · 早期上下文已自动压缩
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 text-xs shrink-0">
            {turns.length > 0 && (
              <button
                type="button"
                disabled={sending}
                onClick={() => {
                  setSelectingForNote((v) => !v);
                  setSelectedTurnIds([]);
                }}
                title="勾选多条聊天记录存为笔记或追加到已有笔记"
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-[6px] border whitespace-nowrap disabled:opacity-40 ${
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
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[6px] border border-rule bg-paper/60 text-ink-2 hover:text-accent hover:border-accent/40 whitespace-nowrap disabled:opacity-40"
              >
                <Pin className="w-3.5 h-3.5 shrink-0" />
                <span>记忆</span>
              </button>
            )}
          </div>
        </header>

        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {loadingSession ? (
            <div className="max-w-lg mx-auto py-16 text-center text-sm text-ink-2">
              正在加载会话记录…
            </div>
          ) : turns.length === 0 ? (
            <div className="max-w-md mx-auto my-14 p-8 rounded-2xl bg-sheet border border-rule/80 shadow-card text-center">
              <div className="w-11 h-11 rounded-xl bg-accent-soft text-accent flex items-center justify-center mx-auto mb-3">
                <Sparkles className="w-5 h-5" />
              </div>
              <h2 className="text-base font-semibold text-ink mb-1.5">发起跨篇学术研究对话</h2>
              <p className="text-xs leading-relaxed text-ink-2">
                选择左侧论文后即可发起多篇方法对比、实验表格核对或综述思路梳理，每条结论支持一键溯源至 PDF 原文。
              </p>
            </div>
          ) : (
            turns.map((t) =>
              t.role === "user" ? (
                <div key={t.id} className="max-w-3xl mx-auto flex items-start justify-end gap-2">
                  {selectingForNote && (
                    <input
                      type="checkbox"
                      checked={selectedTurnIds.includes(t.id)}
                      onChange={() => toggleSelectTurn(t.id)}
                      className="mt-2.5 accent-accent shrink-0"
                      aria-label="选择此条提问"
                    />
                  )}
                  <div className="max-w-[78%] px-4 py-2.5 rounded-2xl rounded-tr-sm bg-accent text-sm text-white shadow-sm whitespace-pre-wrap break-words">
                    {t.content}
                  </div>
                </div>
              ) : (
                <div key={t.id} className="max-w-3xl mx-auto flex items-start justify-start gap-2">
                  {selectingForNote && t.status !== "streaming" && (
                    <input
                      type="checkbox"
                      checked={selectedTurnIds.includes(t.id)}
                      onChange={() => toggleSelectTurn(t.id)}
                      className="mt-3 accent-accent shrink-0"
                      aria-label="选择此条回答"
                    />
                  )}
                  <div className="max-w-[88%] bg-sheet border border-rule/80 rounded-2xl rounded-tl-sm shadow-card p-4 space-y-2.5">
                    {t.appliedMethodology && (
                      <AppliedMethodologyBadge methodology={t.appliedMethodology} />
                    )}
                    {t.rewrittenQuery && <RewrittenQueryBanner query={t.rewrittenQuery} />}
                    {t.stepsCount > 0 && (
                      <div className="text-xs text-accent">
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
                      <div className="text-sm text-ink-2">正在检索与综合证据…</div>
                    ) : (
                      <div className="text-sm text-ink-2">（本次未生成有效正文，请重试）</div>
                    )}
                    {t.status === "complete" && t.content && (
                      <div className="pt-2 border-t border-rule/60 flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] text-ink-2/80">
                          {t.modelName ? `模型：${t.modelName}` : ""}
                        </span>
                        <button
                          type="button"
                          onClick={() => handleSaveAsNote(t)}
                          disabled={savedNoteIds[t.id]}
                          className={`inline-flex items-center gap-1 text-xs ${savedNoteIds[t.id] ? "text-accent font-medium" : "text-ink-2 hover:text-accent"}`}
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

        {noteNotice && (
          <div className="px-6 py-1.5 border-t border-accent/25 bg-accent-soft/80 flex items-center justify-between text-xs text-accent">
            <span>{noteNotice}</span>
            <div className="flex items-center gap-3">
              <Link to="/notes" className="font-medium underline">
                前往笔记页查看
              </Link>
              <button type="button" onClick={() => setNoteNotice(null)} className="hover:text-ink">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        {selectingForNote && (
          <div className="px-6 py-2.5 border-t border-accent/30 bg-paper/90">
            <div className="max-w-3xl mx-auto flex items-center gap-2 flex-wrap">
              <span className="text-xs text-ink font-medium">
                已选择 {selectedTurnIds.length} 条记录
              </span>
              <select
                value={targetNoteId}
                onChange={(e) => setTargetNoteId(e.target.value)}
                className="flex-1 min-w-[180px] px-2.5 py-1 text-xs border border-rule rounded-[6px] bg-sheet text-ink"
              >
                <option value="__new__">存为新笔记</option>
                {existingNotes.map((n) => (
                  <option key={n.id} value={n.id}>
                    追加到：{n.content_md.split("\n")[0]?.replace(/^#+\s*/, "").slice(0, 26) || "未命名笔记"}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={selectedTurnIds.length === 0 || savingBatch}
                onClick={handleSaveSelectedToNote}
                className="px-3 py-1 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-40"
              >
                {savingBatch ? "保存中…" : "加入笔记"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setSelectingForNote(false);
                  setSelectedTurnIds([]);
                }}
                className="px-2.5 py-1 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
              >
                取消
              </button>
            </div>
          </div>
        )}

        <div className="px-4 py-3 border-t border-rule bg-sheet shrink-0">
          <div className="max-w-3xl mx-auto space-y-2">
            <MethodologyBar
              scope="multi"
              variant="composer"
              selectedId={activeMethodology?.id}
              disabled={sending}
              onSelect={(m: MethodologyPublic, expandedPrompt: string) => {
                setActiveMethodology(m);
                if (isExploratoryMethodology(m.id)) {
                  setReasoningMode("exploratory");
                }
                setInput(expandedPrompt);
                inputRef.current?.focus();
              }}
            />
            {activeMethodology && (
              <div className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-[6px] border border-accent/30 bg-accent-soft/80 text-xs text-accent">
                <span className="truncate">
                  已套用方法论：<strong>{activeMethodology.name}</strong>（可直接编辑下方内容后点击发送）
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
            <div className="border border-rule rounded-xl bg-[#f8fafc] focus-within:border-accent focus-within:bg-sheet transition-colors shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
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
                placeholder="输入跨篇研究问题… 输入 @ 可主动调用方法论（Enter 发送，Shift+Enter 换行）"
                className="w-full px-3 pt-2.5 pb-1.5 bg-transparent text-sm leading-relaxed text-ink resize-none focus:outline-none placeholder:text-slate-400"
              />
              <div className="px-2.5 py-1.5 border-t border-rule/60 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <div className="inline-flex items-center p-0.5 rounded-md bg-slate-200/60 text-[11px] shrink-0">
                    {(
                      [
                        ["auto", "自动"],
                        ["fast", "快速"],
                        ["agentic", "深度研究"],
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
                    <span>{reasoningMode === "exploratory" ? "思辨推演" : "严格溯源"}</span>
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
                  className="ml-auto inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-semibold whitespace-nowrap shrink-0 shadow-sm transition-colors disabled:opacity-40"
                >
                  <Send className="w-3 h-3 shrink-0" />
                  <span>发送</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <ResizeHandle
        onMouseDown={rightSidebar.onMouseDown}
        onDoubleClick={rightSidebar.onDoubleClick}
        isDragging={rightSidebar.isDragging}
        className="hidden xl:flex"
        label="拖动调整引用来源侧边栏宽度（双击恢复默认）"
      />

      {/* Right: Cited sources panel */}
      <aside
        style={{ width: rightSidebar.width }}
        className="border-l border-rule bg-sheet p-4 overflow-y-auto shrink-0 hidden xl:block"
      >
        <h2 className="text-sm font-semibold text-ink mb-3">引用来源预览</h2>
        {activeCitations.length === 0 ? (
          <p className="text-xs text-ink-2">提问后此处展示所有被引用论文及页码定位入口。</p>
        ) : (
          <div className="space-y-2.5">
            {activeCitations.map((c) => (
              <div
                key={c.id}
                className="p-3 rounded-[6px] border border-rule bg-paper/40 hover:border-accent text-xs space-y-1.5"
              >
                <Link
                  to={`/papers/${c.paper_id}`}
                  state={{ highlightCitation: c, fromChat: true, fromSessionId: sessionId }}
                  className="block font-medium text-accent hover:underline"
                >
                  [{c.id}] {c.paper_short} · 第 {(c.page_start ?? 0) + 1} 页
                  {c.kind === "figure" ? " · 图" : c.kind === "table" ? " · 表" : ""}
                </Link>
                {(c.kind === "figure" || c.kind === "table") && c.asset_block_id && (
                  <PaperAssetImage
                    paperId={c.paper_id}
                    blockId={c.asset_block_id}
                    compact
                  />
                )}
                <p className="text-ink-2 line-clamp-3">{c.snippet}</p>
              </div>
            ))}
          </div>
        )}
      </aside>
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
