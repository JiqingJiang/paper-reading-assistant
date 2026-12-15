import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Send,
  ThumbsUp,
  ThumbsDown,
  AlertTriangle,
  BookmarkPlus,
  Check,
  ChevronDown,
  ChevronRight,
  ListChecks,
  Pin,
  Plus,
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
import { trackEvent } from "@/api/telemetry";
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
import { MarkdownWithCitations, getCitationBadgeMeta } from "@/components/MarkdownWithCitations";
import { MethodologyBar } from "@/components/MethodologyBar";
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
import { SessionMemoryModal } from "@/components/SessionMemoryModal";

interface AgentStepItem {
  step_no: number;
  thought: string;
  tool_name: string;
  observation_summary: string;
  latency_ms: number;
  status?: "ok" | "empty" | "error";
}

interface AgentBudgetItem {
  steps_used: number;
  max_steps: number;
  tokens_used: number;
  token_budget: number;
  elapsed_ms: number;
  timeout_s: number;
  termination_reason: "sufficient" | "max_steps" | "token_budget" | "timeout" | "error";
}

const TERMINATION_LABELS: Record<string, string> = {
  sufficient: "证据充分",
  max_steps: "达步数上限",
  token_budget: "达 Token 上限",
  timeout: "达耗时上限",
  error: "执行异常",
};

interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "streaming" | "complete" | "refused" | "error";
  stageText?: string;
  rewrittenQuery?: string;
  appliedMethodology?: { id: string; name: string; source: string };
  citations: CitationItem[];
  verdicts: SentenceVerdictItem[];
  agentSteps?: AgentStepItem[];
  agentPlanReason?: string;
  agentBudget?: AgentBudgetItem;
  feedbackGiven?: string;
  modelName?: string;
  thinkingText?: string;
}

const STAGE_LABELS: Record<string, string> = {
  routing: "正在分析问题复杂度…",
  planning: "正在制定研究检索计划…",
  rewriting: "正在理解上下文…",
  retrieving: "正在查找相关段落…",
  generating: "正在整理回答…",
  verifying: "正在核对引用…",
};

function mapStoredMessage(m: ChatMessagePublic): UiMessage {
  return {
    id: m.id,
    role: m.role === "user" ? "user" : "assistant",
    content: m.content,
    status: m.status === "refused" ? "refused" : "complete",
    citations: (m.citations as unknown as CitationItem[]) ?? [],
    verdicts: (m.verdicts as unknown as SentenceVerdictItem[]) ?? [],
    agentSteps: (m.agent_steps as unknown as AgentStepItem[]) ?? [],
    modelName: extractModelFromUsage(m.usage),
  };
}

export interface PendingQaPrompt {
  id: string;
  content: string;
  methodologyId?: string;
  mode?: "auto" | "fast" | "agentic";
}

interface Props {
  paperId: string;
  paperTitle: string;
  onLocateCitation: (citation: CitationItem) => void;
  onOpenNotes?: () => void;
  pendingPrompt?: PendingQaPrompt | null;
  onConsumedPendingPrompt?: () => void;
}

export function QaPanel({
  paperId,
  paperTitle,
  onLocateCitation,
  onOpenNotes,
  pendingPrompt,
  onConsumedPendingPrompt,
}: Props) {
  const qc = useQueryClient();
  const [sessions, setSessions] = useState<ChatSessionPublic[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"auto" | "fast" | "agentic">("auto");
  const [reasoningMode, setReasoningMode] = useState<"grounded" | "exploratory">("grounded");
  const [selectedModel, setSelectedModel] = useSelectedLlmModel();
  const [thinkingDepth, setThinkingDepth] = useThinkingDepth();
  const [sending, setSending] = useState(false);
  const [openSources, setOpenSources] = useState<Record<string, boolean>>({});
  const [openTimeline, setOpenTimeline] = useState<Record<string, boolean>>({});
  const [flaggedCitations, setFlaggedCitations] = useState<Record<string, boolean>>({});
  const [feedbackMap, setFeedbackMap] = useState<Record<string, string>>({});
  const [activeMethodology, setActiveMethodology] = useState<MethodologyPublic | null>(null);
  const [savedNoteIds, setSavedNoteIds] = useState<Record<string, boolean>>({});
  const [selectingForNote, setSelectingForNote] = useState(false);
  const [selectedMsgIds, setSelectedMsgIds] = useState<string[]>([]);
  const [targetNoteId, setTargetNoteId] = useState<string>("__new__");
  const [savingBatch, setSavingBatch] = useState(false);
  const [noteNotice, setNoteNotice] = useState<string | null>(null);
  const [showMemoryModal, setShowMemoryModal] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const activeSession = sessions.find((s) => s.id === sessionId) ?? null;

  const [activeMention, setActiveMention] = useState<ActiveMention | null>(null);
  const [mentionIdx, setMentionIdx] = useState(0);

  const { data: paperNotes = [] } = useQuery({
    queryKey: ["paper-notes", paperId],
    queryFn: () => api.listNotes({ paper_id: paperId }),
  });

  const { data: paperMethodologies = [] } = useQuery({
    queryKey: ["methodologies", "paper"],
    queryFn: () => api.listMethodologies("paper"),
  });

  const mentionCandidates = activeMention
    ? filterMentionCandidates(paperMethodologies, activeMention.query)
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
    window.setTimeout(() => textareaRef.current?.focus(), 0);
  };

  const handleLocateWithTelemetry = useCallback(
    (cit: CitationItem, msgId?: string) => {
      trackEvent({
        event_type: "citation_click",
        paper_id: cit.paper_id || paperId,
        session_id: sessionId,
        message_id: msgId ?? null,
        citation_id: cit.id,
        meta: {
          verdict_label: cit.verdict_label,
          match_level: cit.match_level,
          locate_status: cit.locate_status,
        },
      });
      onLocateCitation(cit);
    },
    [onLocateCitation, paperId, sessionId]
  );

  const handleSaveAsNote = async (msg: UiMessage) => {
    if (!msg.content || savedNoteIds[msg.id]) return;
    await api.createNote({
      paper_id: paperId,
      source_type: "qa",
      content_md: appendMediaMarkdownForNote(msg.content, msg.citations),
      source_ref: { citations: msg.citations },
      tags: ["单篇研读"],
    });
    trackEvent({
      event_type: "answer_save_note",
      paper_id: paperId,
      session_id: sessionId,
      message_id: msg.id,
    });
    setSavedNoteIds((prev) => ({ ...prev, [msg.id]: true }));
    setNoteNotice("已保存为本篇笔记");
    qc.invalidateQueries({ queryKey: ["paper-notes", paperId] });
    qc.invalidateQueries({ queryKey: ["notes"] });
  };

  const toggleSelectMsg = (id: string) => {
    setSelectedMsgIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleSaveSelectedToNote = async () => {
    const picked = messages.filter(
      (m) => selectedMsgIds.includes(m.id) && m.content.trim() && m.status !== "streaming"
    );
    if (picked.length === 0) return;
    setSavingBatch(true);
    try {
      const existingNote =
        targetNoteId !== "__new__" ? paperNotes.find((n) => n.id === targetNoteId) : undefined;
      if (existingNote) {
        const ref = (existingNote.source_ref ?? {}) as Record<string, unknown>;
        const existingCits = Array.isArray(ref.citations) ? (ref.citations as CitationItem[]) : [];
        const merged = mergeChatItemsIntoNote(picked, {
          content_md: existingNote.content_md,
          citations: existingCits,
        });
        await api.updateNote(existingNote.id, {
          content_md: merged.content_md,
          source_ref: { citations: merged.citations },
        });
        setNoteNotice(`已将 ${picked.length} 条记录追加到笔记`);
      } else {
        const merged = mergeChatItemsIntoNote(picked);
        await api.createNote({
          paper_id: paperId,
          source_type: "qa",
          content_md: merged.content_md,
          source_ref: { citations: merged.citations },
          tags: ["单篇研读"],
        });
        setNoteNotice(`已将 ${picked.length} 条记录存为新笔记`);
      }
      setSelectedMsgIds([]);
      setSelectingForNote(false);
      qc.invalidateQueries({ queryKey: ["paper-notes", paperId] });
      qc.invalidateQueries({ queryKey: ["notes"] });
    } finally {
      setSavingBatch(false);
    }
  };
  const consumedPromptIdRef = useRef<string | null>(null);

  const loadSessionMessages = useCallback(async (sid: string) => {
    setLoadingHistory(true);
    try {
      const stored = await api.listChatMessages(sid);
      setMessages(stored.map(mapStoredMessage));
    } catch {
      setMessages([]);
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  // Load saved sessions for this paper whenever paperId changes
  useEffect(() => {
    let cancelled = false;
    setSessionId(null);
    setMessages([]);
    api
      .listChatSessions()
      .then((all) => {
        if (cancelled) return;
        const matched = all.filter(
          (s) => s.scope_type === "paper" && (s.scope_ids ?? []).includes(paperId)
        );
        setSessions(matched);
        if (matched.length > 0) {
          setSessionId(matched[0].id);
          loadSessionMessages(matched[0].id);
        }
      })
      .catch(() => {
        if (!cancelled) setSessions([]);
      });
    return () => {
      cancelled = true;
    };
  }, [paperId, loadSessionMessages]);

  // Focus input on '/' shortcut (specs/08 §5)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") {
        e.preventDefault();
        textareaRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const handleNewSession = () => {
    if (sending) return;
    setSessionId(null);
    setMessages([]);
    textareaRef.current?.focus();
  };

  const handleDeleteSession = async () => {
    if (!sessionId || sending) return;
    const toDelete = sessionId;
    await api.deleteChatSession(toDelete);
    const remaining = sessions.filter((s) => s.id !== toDelete);
    setSessions(remaining);
    if (remaining.length > 0) {
      setSessionId(remaining[0].id);
      loadSessionMessages(remaining[0].id);
    } else {
      setSessionId(null);
      setMessages([]);
    }
  };

  const ensureSession = async (firstQuestion: string): Promise<string> => {
    if (sessionId) return sessionId;
    const title = firstQuestion.slice(0, 28) || paperTitle.slice(0, 28) || "单篇研读";
    const sess = await api.createChatSession({
      title,
      scope_type: "paper",
      scope_ids: [paperId],
      settings: { mode },
    });
    setSessionId(sess.id);
    setSessions((prev) => [sess, ...prev]);
    return sess.id;
  };

  const handleSend = async (
    customPrompt?: string,
    allowGeneral = false,
    opts?: { methodologyId?: string; overrideMode?: "auto" | "fast" | "agentic" }
  ) => {
    const question = (customPrompt ?? input).trim();
    if (!question || sending) return;
    const usedMethodologyId = opts?.methodologyId ?? activeMethodology?.id;
    const effectiveMode =
      opts?.overrideMode ??
      (mode === "auto" && activeMethodology ? activeMethodology.recommended_mode : mode);
    if (!customPrompt) {
      setInput("");
      setActiveMethodology(null);
    }
    setSending(true);

    const userMsgId = `u-${Date.now()}`;
    const asstMsgId = `a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: question, status: "complete", citations: [], verdicts: [] },
      {
        id: asstMsgId,
        role: "assistant",
        content: "",
        status: "streaming",
        stageText: "正在查找相关段落…",
        citations: [],
        verdicts: [],
        agentSteps: [],
      },
    ]);

    try {
      const sid = await ensureSession(question);
      await api.streamChatMessage(
        sid,
        {
          content: question,
          mode: effectiveMode,
          reasoning_mode: reasoningMode,
          allow_general_knowledge: allowGeneral,
          methodology_id: usedMethodologyId,
          provider_id: selectedModel?.providerId,
          model: selectedModel?.model,
          thinking_depth: thinkingDepth,
        },
        (event, data) => {
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== asstMsgId) return m;
              if (event === "status") {
                const st = String(data.stage ?? "");
                return { ...m, stageText: STAGE_LABELS[st] || st };
              }
              if (event === "query_rewritten") {
                return { ...m, rewrittenQuery: String(data.rewritten ?? "") };
              }
              if (event === "methodology_selected") {
                return {
                  ...m,
                  appliedMethodology: {
                    id: String(data.id ?? ""),
                    name: String(data.name ?? ""),
                    source: String(data.source ?? "auto"),
                  },
                };
              }
              if (event === "agent_plan") {
                return { ...m, agentPlanReason: String(data.reason ?? "") };
              }
              if (event === "agent_step") {
                const step = data as unknown as AgentStepItem;
                return { ...m, agentSteps: [...(m.agentSteps ?? []), step] };
              }
              if (event === "agent_summary" && data.budget) {
                return { ...m, agentBudget: data.budget as AgentBudgetItem };
              }
              if (event === "thinking") {
                return {
                  ...m,
                  thinkingText: (m.thinkingText ?? "") + String(data.text ?? ""),
                  stageText: "正在深度思考…",
                };
              }
              if (event === "token") {
                return { ...m, content: m.content + String(data.text ?? ""), stageText: undefined };
              }
              if (event === "citations") {
                return { ...m, citations: (data.citations as CitationItem[]) ?? [] };
              }
              if (event === "verification") {
                return { ...m, verdicts: (data.verdicts as SentenceVerdictItem[]) ?? [] };
              }
              if (event === "refusal") {
                return {
                  ...m,
                  status: "refused",
                  content: String(data.reason ?? "在所选论文中未找到直接相关内容。"),
                  stageText: undefined,
                };
              }
              if (event === "done") {
                if (data.memory_updated) {
                  api
                    .listChatSessions()
                    .then((all) => {
                      const matched = all.filter(
                        (s) => s.scope_type === "paper" && (s.scope_ids ?? []).includes(paperId)
                      );
                      setSessions(matched);
                    })
                    .catch(() => {});
                }
                return {
                  ...m,
                  id: String(data.message_id ?? m.id),
                  status: m.status === "refused" ? "refused" : "complete",
                  stageText: undefined,
                  modelName: typeof data.model === "string" ? data.model : m.modelName,
                };
              }
              return m;
            })
          );
        }
      );
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === asstMsgId
            ? {
                ...m,
                status: "error",
                content: err instanceof Error ? err.message : "回答生成失败，请重试。",
                stageText: undefined,
              }
            : m
        )
      );
    } finally {
      setSending(false);
    }
  };

  useEffect(() => {
    if (!pendingPrompt || sending) return;
    if (consumedPromptIdRef.current === pendingPrompt.id) return;
    consumedPromptIdRef.current = pendingPrompt.id;
    onConsumedPendingPrompt?.();
    setInput(pendingPrompt.content);
    if (pendingPrompt.methodologyId) {
      setActiveMethodology({
        id: pendingPrompt.methodologyId,
        name: "概念/公式 5 步讲人话",
        scope: "both",
        description: "",
        default_prompt: "",
        recommended_mode: pendingPrompt.mode ?? "fast",
        steps: [],
        system_hint: "",
        is_builtin: true,
      });
    }
    window.setTimeout(() => textareaRef.current?.focus(), 0);
  }, [pendingPrompt, sending, onConsumedPendingPrompt]);

  return (
    <div className="h-full flex flex-col">
      {/* Compact Session Bar */}
      <div className="px-3 py-1.5 border-b border-rule bg-paper/40 flex items-center justify-between gap-2 shrink-0">
        <select
          value={sessionId ?? ""}
          disabled={sending}
          onChange={(e) => {
            const nextId = e.target.value;
            if (!nextId) {
              handleNewSession();
              return;
            }
            setSessionId(nextId);
            loadSessionMessages(nextId);
          }}
          className="flex-1 min-w-0 px-2 py-1 text-xs border border-rule rounded-[5px] bg-sheet text-ink truncate"
          aria-label="切换历史会话"
        >
          <option value="">新对话</option>
          {sessions.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title || "单篇研读"}
            </option>
          ))}
        </select>
        <button
          type="button"
          disabled={sending}
          onClick={handleNewSession}
          title="新建对话"
          className="p-1 rounded-[5px] border border-rule bg-sheet text-ink-2 hover:text-accent disabled:opacity-40"
        >
          <Plus className="w-3.5 h-3.5" />
        </button>
        {messages.length > 0 && (
          <button
            type="button"
            disabled={sending}
            onClick={() => {
              setSelectingForNote((v) => !v);
              setSelectedMsgIds([]);
            }}
            title="勾选多条问答记录添加到本篇笔记"
            className={`inline-flex items-center gap-1 px-1.5 py-1 rounded-[5px] border text-[11px] disabled:opacity-40 shrink-0 ${
              selectingForNote
                ? "border-accent bg-accent-soft text-accent font-medium"
                : "border-rule bg-sheet text-ink-2 hover:text-accent"
            }`}
          >
            <ListChecks className="w-3 h-3" />
            <span>选入笔记</span>
          </button>
        )}
        {activeSession && (
          <button
            type="button"
            disabled={sending}
            onClick={() => setShowMemoryModal(true)}
            title="查看/编辑会话记忆与钉选约束"
            className="inline-flex items-center gap-1 px-1.5 py-1 rounded-[5px] border border-rule bg-sheet text-[11px] text-ink-2 hover:text-accent disabled:opacity-40 shrink-0"
          >
            <Pin className="w-3 h-3" />
            <span>记忆</span>
          </button>
        )}
        {sessionId && (
          <button
            type="button"
            disabled={sending}
            onClick={handleDeleteSession}
            title="删除当前会话"
            className="p-1 rounded-[5px] border border-rule bg-sheet text-ink-2 hover:text-unsupported disabled:opacity-40"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      <MethodologyBar
        scope="paper"
        selectedId={activeMethodology?.id}
        disabled={sending}
        onSelect={(m: MethodologyPublic, expandedPrompt: string) => {
          setActiveMethodology(m);
          if (isExploratoryMethodology(m.id)) {
            setReasoningMode("exploratory");
          }
          setInput(expandedPrompt);
          textareaRef.current?.focus();
        }}
      />

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {loadingHistory ? (
          <div className="py-8 text-center text-xs text-ink-2">正在加载历史对话…</div>
        ) : messages.length === 0 ? (
          <div className="py-8 text-center space-y-2">
            <p className="text-sm text-ink">向这篇论文提问</p>
            <p className="text-xs text-ink-2">
              每句事实性回答都会标注来源角标，点击即可在左侧 PDF 高亮原文。
            </p>
            <div className="pt-2 flex flex-wrap justify-center gap-1.5">
              {["这篇论文的核心方法是什么？", "主要实验结果有哪些？", "论文提出了哪些局限？"].map(
                (q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => handleSend(q)}
                    className="px-2.5 py-1 rounded-[6px] border border-rule bg-paper text-xs text-ink-2 hover:text-ink hover:border-accent/50"
                  >
                    {q}
                  </button>
                )
              )}
            </div>
          </div>
        ) : null}

        {messages.map((msg) => (
          <div key={msg.id} className="space-y-1.5">
            {msg.role === "user" ? (
              <div className="flex items-start justify-end gap-2">
                {selectingForNote && (
                  <input
                    type="checkbox"
                    checked={selectedMsgIds.includes(msg.id)}
                    onChange={() => toggleSelectMsg(msg.id)}
                    className="mt-2 accent-accent shrink-0"
                    aria-label="选择此条提问"
                  />
                )}
                <div className="max-w-[86%] text-xs leading-relaxed text-white bg-accent px-3.5 py-2.5 rounded-2xl rounded-tr-sm shadow-sm whitespace-pre-wrap break-words">
                  {msg.content}
                </div>
              </div>
            ) : (
              <div className="flex items-start gap-2">
                {selectingForNote && msg.status !== "streaming" && (
                  <input
                    type="checkbox"
                    checked={selectedMsgIds.includes(msg.id)}
                    onChange={() => toggleSelectMsg(msg.id)}
                    className="mt-1 accent-accent shrink-0"
                    aria-label="选择此条回答"
                  />
                )}
              <div className="space-y-2 max-w-[95%] flex-1 min-w-0">
                {/* Collapsible Agentic research timeline & budget guardrails (FR-18) */}
                {msg.agentSteps && msg.agentSteps.length > 0 && (
                  <div className="border border-rule rounded-lg bg-[#f8fafc] text-xs">
                    <button
                      type="button"
                      onClick={() =>
                        setOpenTimeline((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                      }
                      className="w-full px-2.5 py-1.5 flex items-center justify-between gap-2 text-slate-700 hover:text-ink"
                    >
                      <span className="inline-flex items-center gap-1.5 font-medium min-w-0 truncate">
                        <span
                          className={`w-2 h-2 rounded-full shrink-0 ${
                            msg.agentBudget?.termination_reason === "error"
                              ? "bg-red-500"
                              : "bg-emerald-500"
                          }`}
                        />
                        <span className="truncate">
                          已执行 {msg.agentSteps.length}
                          {msg.agentBudget ? `/${msg.agentBudget.max_steps}` : ""} 步深度研究
                        </span>
                        {msg.agentBudget && (
                          <span className="text-[10px] font-normal text-ink-2 shrink-0">
                            · ~{msg.agentBudget.tokens_used} tok · {msg.agentBudget.elapsed_ms}ms ·{" "}
                            {TERMINATION_LABELS[msg.agentBudget.termination_reason] ||
                              msg.agentBudget.termination_reason}
                          </span>
                        )}
                      </span>
                      {openTimeline[msg.id] ? (
                        <ChevronDown className="w-3.5 h-3.5 shrink-0" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5 shrink-0" />
                      )}
                    </button>
                    {openTimeline[msg.id] && (
                      <div className="px-2.5 pb-2 space-y-1.5 border-t border-rule pt-1.5">
                        {msg.agentPlanReason && (
                          <div className="text-[11px] text-ink-2">
                            触发原因：<span className="text-ink">{msg.agentPlanReason}</span>
                          </div>
                        )}
                        {msg.agentSteps.map((st) => (
                          <div key={st.step_no} className="text-[11px] text-ink-2 flex items-start gap-1.5">
                            <span
                              className={`px-1 rounded text-[10px] shrink-0 ${
                                st.status === "error"
                                  ? "bg-red-50 text-unsupported border border-red-200"
                                  : st.status === "empty"
                                    ? "bg-amber-50 text-partial border border-amber-200"
                                    : "bg-emerald-50 text-supported border border-emerald-200"
                              }`}
                            >
                              {st.status === "error" ? "失败" : st.status === "empty" ? "无新增" : "正常"}
                            </span>
                            <span>
                              <span className="font-medium text-ink">
                                {st.step_no}. {st.tool_name}
                              </span>{" "}
                              · {st.observation_summary} ({st.latency_ms}ms)
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {msg.appliedMethodology && (
                  <AppliedMethodologyBadge methodology={msg.appliedMethodology} />
                )}

                {msg.rewrittenQuery && <RewrittenQueryBanner query={msg.rewrittenQuery} compact />}

                {msg.thinkingText && (
                  <ThinkingProcessBlock thinkingText={msg.thinkingText} compact />
                )}

                {msg.stageText && (
                  <div className="text-xs text-ink-2">{msg.stageText}</div>
                )}

                {msg.content && (
                  <MarkdownWithCitations
                    content={msg.content}
                    citations={msg.citations}
                    verdicts={msg.verdicts}
                    onLocateCitation={(cit) => handleLocateWithTelemetry(cit, msg.id)}
                    compact
                  />
                )}

                {msg.citations.length > 0 && (
                  <CitationMediaStrip
                    citations={msg.citations}
                    onLocateCitation={onLocateCitation}
                  />
                )}

                {msg.status === "refused" && (
                  <div className="pt-1">
                    <button
                      type="button"
                      onClick={() => {
                        const prevUser = [...messages]
                          .reverse()
                          .find((x) => x.role === "user");
                        if (prevUser) handleSend(prevUser.content, true);
                      }}
                      className="text-xs text-accent underline"
                    >
                      允许结合通用知识重新回答
                    </button>
                  </div>
                )}

                {/* Collapsible Sources & Feedback bar */}
                {msg.status === "complete" && (
                  <div className="pt-2 border-t border-rule/70 space-y-2">
                    {msg.citations.length > 0 && (
                      <div>
                        <button
                          type="button"
                          onClick={() =>
                            setOpenSources((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                          }
                          className="inline-flex items-center gap-1 text-xs text-ink-2 hover:text-ink"
                        >
                          {openSources[msg.id] ? (
                            <ChevronDown className="w-3.5 h-3.5" />
                          ) : (
                            <ChevronRight className="w-3.5 h-3.5" />
                          )}
                          <span>参考来源（{msg.citations.length}）</span>
                        </button>
                        {openSources[msg.id] && (
                          <div className="mt-1.5 space-y-1.5">
                            {msg.citations.map((c) => {
                              const badge = getCitationBadgeMeta(c);
                              const flagKey = `${msg.id}:${c.id}`;
                              const isFlagged = Boolean(flaggedCitations[flagKey]);
                              const matchLabel =
                                c.match_level === "exact"
                                  ? "精确句段"
                                  : c.match_level === "fuzzy"
                                    ? "模糊句段"
                                    : c.match_level === "none"
                                      ? "未定位"
                                      : "段落级";
                              return (
                                <div
                                  key={c.id}
                                  className="p-2 rounded-[6px] bg-paper border border-rule text-xs space-y-1"
                                >
                                  <div className="flex items-center justify-between gap-2">
                                    <button
                                      type="button"
                                      onClick={() => onLocateCitation(c)}
                                      className="font-medium text-ink hover:text-accent text-left truncate"
                                    >
                                      [{c.id}] {c.paper_short} · 第 {(c.page_start ?? 0) + 1} 页
                                      {c.section_path?.length ? ` · ${c.section_path.join(" > ")}` : ""}
                                    </button>
                                    <div className="flex items-center gap-1.5 shrink-0">
                                      <span
                                        className={`px-1.5 py-0.5 rounded text-[10px] border font-medium ${badge.pillClass}`}
                                      >
                                        {badge.label}
                                        {typeof c.confidence === "number" && c.confidence > 0
                                          ? ` ${Math.round(c.confidence * 100)}%`
                                          : ""}
                                      </span>
                                      <span className="text-[10px] text-ink-2">{matchLabel}</span>
                                      <button
                                        type="button"
                                        disabled={isFlagged}
                                        onClick={() => {
                                          setFlaggedCitations((prev) => ({ ...prev, [flagKey]: true }));
                                          api
                                            .submitFeedback(msg.id, "citation_error", c.aligned_quote || c.snippet.slice(0, 120), {
                                              citationId: c.id,
                                              errorCategory:
                                                c.locate_status === "unlocated"
                                                  ? "unlocated"
                                                  : c.verdict_label === "unsupported"
                                                    ? "unsupported_claim"
                                                    : "wrong_span",
                                            })
                                            .catch(() => {});
                                        }}
                                        title="一键标记此引用错误并加入优化回归集"
                                        className={`px-1.5 py-0.5 rounded text-[10px] border transition-colors ${
                                          isFlagged
                                            ? "border-amber-200 bg-amber-50 text-partial"
                                            : "border-rule bg-sheet text-ink-2 hover:text-unsupported hover:border-unsupported/40"
                                        }`}
                                      >
                                        {isFlagged ? "已标记" : "标错"}
                                      </button>
                                    </div>
                                  </div>
                                  {c.aligned_quote && (
                                    <div className="text-[11px] text-ink bg-amber-50/60 border-l-2 border-amber-300 pl-2 py-0.5 line-clamp-2">
                                      {c.aligned_quote}
                                    </div>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => onLocateCitation(c)}
                                    className="w-full text-left text-ink-2 hover:text-ink line-clamp-2"
                                  >
                                    {c.snippet}
                                  </button>
                                  {c.failure_reason && (
                                    <div className="text-[10px] text-partial">原因：{c.failure_reason}</div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    )}

                    <div className="flex items-center gap-2.5 text-xs text-ink-2 flex-wrap">
                      <button
                        type="button"
                        onClick={() => handleSaveAsNote(msg)}
                        disabled={savedNoteIds[msg.id]}
                        className={`inline-flex items-center gap-1 ${savedNoteIds[msg.id] ? "text-accent font-medium" : "hover:text-accent"}`}
                        title="保存为双向锚定笔记（保留全部引用坐标）"
                      >
                        {savedNoteIds[msg.id] ? (
                          <Check className="w-3.5 h-3.5" />
                        ) : (
                          <BookmarkPlus className="w-3.5 h-3.5" />
                        )}
                        <span>{savedNoteIds[msg.id] ? "已存为笔记" : "存为笔记"}</span>
                      </button>
                      <span className="text-rule">|</span>
                      <button
                        type="button"
                        onClick={() => {
                          setFeedbackMap((prev) => ({ ...prev, [msg.id]: "up" }));
                          api.submitFeedback(msg.id, "up").catch(() => {});
                        }}
                        className={`inline-flex items-center gap-1 ${feedbackMap[msg.id] === "up" ? "text-accent font-medium" : "hover:text-accent"}`}
                        title="有帮助"
                      >
                        <ThumbsUp className="w-3.5 h-3.5" />
                        <span>有用</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setFeedbackMap((prev) => ({ ...prev, [msg.id]: "down" }));
                          api.submitFeedback(msg.id, "down").catch(() => {});
                        }}
                        className={`inline-flex items-center gap-1 ${feedbackMap[msg.id] === "down" ? "text-ink font-medium" : "hover:text-ink"}`}
                        title="无帮助"
                      >
                        <ThumbsDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setFeedbackMap((prev) => ({ ...prev, [msg.id]: "citation_error" }));
                          api.submitFeedback(msg.id, "citation_error").catch(() => {});
                        }}
                        className={`inline-flex items-center gap-1 ${feedbackMap[msg.id] === "citation_error" ? "text-unsupported font-medium" : "hover:text-unsupported"}`}
                        title="反馈引用有误"
                      >
                        <AlertTriangle className="w-3.5 h-3.5" />
                        <span>{feedbackMap[msg.id] === "citation_error" ? "已反馈" : "引用有误"}</span>
                      </button>
                      {msg.modelName && (
                        <span className="ml-auto font-mono text-[10px] text-ink-2/80">
                          {msg.modelName}
                        </span>
                      )}
                    </div>
                  </div>
                )}
              </div>
              </div>
            )}
          </div>
        ))}
      </div>

      {noteNotice && (
        <div className="px-3 py-1.5 border-t border-accent/25 bg-accent-soft/80 flex items-center justify-between text-[11px] text-accent shrink-0">
          <span>{noteNotice}</span>
          <div className="flex items-center gap-2">
            {onOpenNotes && (
              <button
                type="button"
                onClick={() => {
                  setNoteNotice(null);
                  onOpenNotes();
                }}
                className="font-medium underline"
              >
                去笔记页编辑
              </button>
            )}
            <button type="button" onClick={() => setNoteNotice(null)} className="hover:text-ink">
              <X className="w-3 h-3" />
            </button>
          </div>
        </div>
      )}

      {selectingForNote && (
        <div className="px-3 py-2 border-t border-accent/30 bg-paper/90 space-y-1.5 shrink-0">
          <div className="flex items-center justify-between text-[11px] text-ink">
            <span>已选择 {selectedMsgIds.length} 条聊天记录</span>
            <button
              type="button"
              onClick={() => {
                setSelectingForNote(false);
                setSelectedMsgIds([]);
              }}
              className="text-ink-2 hover:text-ink"
            >
              取消
            </button>
          </div>
          <div className="flex items-center gap-1.5">
            <select
              value={targetNoteId}
              onChange={(e) => setTargetNoteId(e.target.value)}
              className="flex-1 min-w-0 px-2 py-1 text-xs border border-rule rounded-[5px] bg-sheet text-ink"
            >
              <option value="__new__">存为新笔记</option>
              {paperNotes.map((n) => (
                <option key={n.id} value={n.id}>
                  追加到：{n.content_md.split("\n")[0]?.replace(/^#+\s*/, "").slice(0, 20) || "未命名笔记"}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={selectedMsgIds.length === 0 || savingBatch}
              onClick={handleSaveSelectedToNote}
              className="px-2.5 py-1 rounded-[5px] bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-40 shrink-0"
            >
              {savingBatch ? "保存中…" : "加入笔记"}
            </button>
          </div>
        </div>
      )}

      {/* Input box */}
      <div className="p-3 border-t border-rule bg-sheet shrink-0">
        {activeMethodology && (
          <div className="mb-1.5 flex items-center justify-between gap-2 px-2.5 py-1 rounded-[6px] border border-accent/30 bg-accent-soft/80 text-[11px] text-accent">
            <span className="truncate">
              已套用方法论：<strong>{activeMethodology.name}</strong>（可直接编辑下方内容后发送）
            </span>
            <button
              type="button"
              onClick={() => setActiveMethodology(null)}
              className="p-0.5 hover:text-ink shrink-0"
              title="取消套用该方法论"
            >
              <X className="w-3 h-3" />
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
            ref={textareaRef}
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
              if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="输入问题，或输入 @ 注入精读方法论模板… (Cmd/Ctrl+Enter 发送)"
            className="w-full px-3 pt-2.5 pb-1.5 bg-transparent text-xs leading-relaxed text-ink resize-none focus:outline-none placeholder:text-slate-400"
          />
          <div className="px-2.5 py-1.5 border-t border-rule/60 space-y-1.5">
            {/* Row 1: Mode segmented pills & grounding toggle */}
            <div className="flex items-center justify-between gap-2">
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
            </div>

            {/* Row 2: Model + Thinking depth + Send button */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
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
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-semibold whitespace-nowrap shrink-0 shadow-sm transition-colors disabled:opacity-40"
              >
                <Send className="w-3 h-3 shrink-0" />
                <span>发送</span>
              </button>
            </div>
          </div>
        </div>
      </div>
      {showMemoryModal && activeSession && (
        <SessionMemoryModal
          session={activeSession}
          onUpdated={(updated) =>
            setSessions((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
          }
          onClose={() => setShowMemoryModal(false)}
        />
      )}
    </div>
  );
}
