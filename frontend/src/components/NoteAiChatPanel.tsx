import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  Check,
  FilePlus2,
  ListPlus,
  Plus,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  api,
  type ChatMessagePublic,
  type ChatSessionPublic,
  type NotePublic,
} from "@/api/client";
import {
  ThinkingProcessBlock,
  extractModelFromUsage,
} from "@/components/ChatSharedWidgets";
import { MarkdownWithCitations } from "@/components/MarkdownWithCitations";
import {
  ModelSelector,
  ThinkingDepthSelector,
  useSelectedLlmModel,
  useThinkingDepth,
} from "@/components/ModelSelector";

interface NoteChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "streaming" | "complete" | "error";
  modelName?: string;
  thinkingText?: string;
}

function mapStoredTurn(m: ChatMessagePublic): NoteChatTurn {
  return {
    id: m.id,
    role: m.role === "user" ? "user" : "assistant",
    content: m.content,
    status: "complete",
    modelName: extractModelFromUsage(m.usage),
  };
}

const STARTER_PROMPTS = [
  "帮我梳理当前笔记的核心逻辑与薄弱环节",
  "基于我的笔记，提出 3 个可延伸的研究问题或实验思路",
  "把笔记内容整合成一段适合论文/组会汇报的流畅表述",
];

interface Props {
  activeNote: NotePublic | null;
  visibleNotes: NotePublic[];
  liveDraft?: string | null;
  onAppendToCurrentNote: (markdown: string) => Promise<void>;
  onCreateNoteFromAi: (markdown: string) => Promise<void>;
}

export function NoteAiChatPanel({
  activeNote,
  visibleNotes,
  liveDraft,
  onAppendToCurrentNote,
  onCreateNoteFromAi,
}: Props) {
  const qc = useQueryClient();
  const [readScope, setReadScope] = useState<"current" | "all">("current");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<NoteChatTurn[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [selectedModel, setSelectedModel] = useSelectedLlmModel();
  const [thinkingDepth, setThinkingDepth] = useThinkingDepth();
  const [appendedIds, setAppendedIds] = useState<Record<string, boolean>>({});
  const [createdIds, setCreatedIds] = useState<Record<string, boolean>>({});
  const [busyActionId, setBusyActionId] = useState<string | null>(null);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const scrollEndRef = useRef<HTMLDivElement>(null);

  const { data: allSessions = [] } = useQuery({
    queryKey: ["chat-sessions"],
    queryFn: api.listChatSessions,
  });

  const noteSessions = useMemo(
    () => allSessions.filter((s) => s.scope_type === "notes"),
    [allSessions]
  );

  const loadSessionMessages = useCallback(async (sid: string) => {
    setLoadingHistory(true);
    try {
      const msgs = await api.listChatMessages(sid);
      setTurns(msgs.map(mapStoredTurn));
    } catch {
      setTurns([]);
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  // Auto-open the latest note discussion session once on mount
  const initializedRef = useRef(false);
  useEffect(() => {
    if (initializedRef.current || noteSessions.length === 0) return;
    initializedRef.current = true;
    const preferred =
      (activeNote
        ? noteSessions.find((s) => (s.scope_ids ?? []).includes(activeNote.id))
        : undefined) ?? noteSessions[0];
    if (preferred) {
      setSessionId(preferred.id);
      loadSessionMessages(preferred.id);
    }
  }, [noteSessions, activeNote, loadSessionMessages]);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns.length]);

  const targetNoteIds = useMemo(() => {
    if (readScope === "current") {
      return activeNote ? [activeNote.id] : [];
    }
    return visibleNotes.slice(0, 10).map((n) => n.id);
  }, [readScope, activeNote, visibleNotes]);

  const readingCount =
    readScope === "current"
      ? activeNote || liveDraft?.trim()
        ? 1
        : 0
      : Math.min(visibleNotes.length, 10);

  const handleNewSession = () => {
    if (sending) return;
    setSessionId(null);
    setTurns([]);
    textareaRef.current?.focus();
  };

  const handleDeleteSession = async () => {
    if (!sessionId || sending) return;
    const toDelete = sessionId;
    await api.deleteChatSession(toDelete);
    qc.invalidateQueries({ queryKey: ["chat-sessions"] });
    const remaining = noteSessions.filter((s) => s.id !== toDelete);
    if (remaining.length > 0) {
      setSessionId(remaining[0].id);
      loadSessionMessages(remaining[0].id);
    } else {
      setSessionId(null);
      setTurns([]);
    }
  };

  const handleSend = async (customText?: string) => {
    const q = (customText ?? input).trim();
    if (!q || sending) return;
    if (!customText) setInput("");
    setSending(true);

    const asstId = `na-${Date.now()}`;
    setTurns((prev) => [
      ...prev,
      { id: `nu-${Date.now()}`, role: "user", content: q, status: "complete" },
      { id: asstId, role: "assistant", content: "", status: "streaming" },
    ]);

    try {
      let sid = sessionId;
      if (!sid) {
        const created: ChatSessionPublic = await api.createChatSession({
          title: `笔记讨论：${q.slice(0, 22)}`,
          scope_type: "notes",
          scope_ids: targetNoteIds,
        });
        sid = created.id;
        setSessionId(sid);
        qc.invalidateQueries({ queryKey: ["chat-sessions"] });
      }

      await api.streamChatMessage(
        sid,
        {
          content: q,
          provider_id: selectedModel?.providerId,
          model: selectedModel?.model,
          thinking_depth: thinkingDepth,
          note_ids: targetNoteIds,
          note_draft_override:
            readScope === "current" && liveDraft && liveDraft.trim() ? liveDraft : undefined,
        },
        (ev, data) => {
          setTurns((prev) =>
            prev.map((t) => {
              if (t.id !== asstId) return t;
              if (ev === "thinking") {
                return { ...t, thinkingText: (t.thinkingText ?? "") + String(data.text ?? "") };
              }
              if (ev === "token") {
                return { ...t, content: t.content + String(data.text ?? "") };
              }
              if (ev === "done") {
                return {
                  ...t,
                  id: String(data.message_id ?? t.id),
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
            ? { ...t, status: "complete", content: t.content || "本次未生成有效回复，请重试。" }
            : t
        )
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "讨论回复生成失败，请稍后重试。";
      setTurns((prev) =>
        prev.map((t) =>
          t.id === asstId ? { ...t, status: "error", content: t.content || msg } : t
        )
      );
    } finally {
      setSending(false);
    }
  };

  const handleAppend = async (turn: NoteChatTurn) => {
    if (!activeNote || !turn.content.trim() || busyActionId) return;
    setBusyActionId(turn.id);
    try {
      await onAppendToCurrentNote(turn.content.trim());
      setAppendedIds((prev) => ({ ...prev, [turn.id]: true }));
    } finally {
      setBusyActionId(null);
    }
  };

  const handleCreateNew = async (turn: NoteChatTurn) => {
    if (!turn.content.trim() || busyActionId) return;
    setBusyActionId(turn.id);
    try {
      await onCreateNoteFromAi(turn.content.trim());
      setCreatedIds((prev) => ({ ...prev, [turn.id]: true }));
    } finally {
      setBusyActionId(null);
    }
  };

  return (
    <div className="h-full flex flex-col bg-sheet">
      {/* Header & Session selector */}
      <div className="h-12 px-3.5 border-b border-rule flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <Sparkles className="w-4 h-4 text-accent shrink-0" />
          <span className="text-xs font-semibold text-ink whitespace-nowrap">AI 笔记讨论</span>
        </div>
        <div className="flex items-center gap-1.5 min-w-0 flex-1 justify-end">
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
            className="max-w-[160px] min-w-0 px-2 py-1 text-[11px] border border-rule rounded-[5px] bg-paper/60 text-ink truncate"
            aria-label="切换笔记讨论会话"
          >
            <option value="">新讨论</option>
            {noteSessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title || "笔记讨论"}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={sending}
            onClick={handleNewSession}
            title="新建笔记讨论"
            className="p-1 rounded-[5px] border border-rule bg-sheet text-ink-2 hover:text-accent disabled:opacity-40 shrink-0"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
          {sessionId && (
            <button
              type="button"
              disabled={sending}
              onClick={handleDeleteSession}
              title="删除当前讨论"
              className="p-1 rounded-[5px] border border-rule bg-sheet text-ink-2 hover:text-unsupported disabled:opacity-40 shrink-0"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Reading scope toggle bar */}
      <div className="px-3 py-2 border-b border-rule/80 bg-paper/50 flex items-center justify-between gap-2 shrink-0">
        <div className="inline-flex items-center p-0.5 rounded-md bg-slate-200/60 text-[11px] shrink-0">
          <button
            type="button"
            onClick={() => setReadScope("current")}
            className={`px-2 py-0.5 rounded-[5px] whitespace-nowrap transition-all ${
              readScope === "current"
                ? "bg-sheet text-accent font-semibold shadow-sm"
                : "text-ink-2 hover:text-ink"
            }`}
          >
            当前笔记
          </button>
          <button
            type="button"
            onClick={() => setReadScope("all")}
            className={`px-2 py-0.5 rounded-[5px] whitespace-nowrap transition-all ${
              readScope === "all"
                ? "bg-sheet text-accent font-semibold shadow-sm"
                : "text-ink-2 hover:text-ink"
            }`}
          >
            当前列表（{Math.min(visibleNotes.length, 10)} 篇）
          </button>
        </div>
        <span className="inline-flex items-center gap-1 text-[11px] text-ink-2 truncate">
          <BookOpen className="w-3 h-3 text-accent shrink-0" />
          <span className="truncate">
            {readingCount > 0 ? `AI 正在阅读 ${readingCount} 篇笔记` : "请先选择或新建笔记"}
          </span>
        </span>
      </div>

      {/* Conversation messages */}
      <div className="flex-1 min-h-0 overflow-y-auto p-3.5 space-y-3.5">
        {loadingHistory ? (
          <div className="py-10 text-center text-xs text-ink-2">正在加载讨论记录…</div>
        ) : turns.length === 0 ? (
          <div className="py-6 space-y-3">
            <div className="p-3.5 rounded-xl border border-rule/80 bg-paper/50 space-y-1.5">
              <div className="text-xs font-semibold text-ink">和 AI 一起探讨你的研究笔记</div>
              <p className="text-[11px] leading-relaxed text-ink-2">
                AI 会实时读取你{readScope === "current" ? "当前打开的笔记（含编辑中草稿）" : "当前筛选列表中的多篇笔记"}，陪你梳理思路、挑出隐含漏洞、发散实验灵感，并支持把讨论结果一键追加回笔记。
              </p>
            </div>
            <div className="space-y-1.5">
              <div className="text-[11px] font-medium text-ink-2 px-0.5">试试这样开始：</div>
              {STARTER_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  disabled={sending || readingCount === 0}
                  onClick={() => handleSend(p)}
                  className="w-full text-left px-3 py-2 rounded-lg border border-rule bg-paper/40 hover:border-accent/50 hover:bg-accent-soft/40 text-xs text-ink transition-colors disabled:opacity-40"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        ) : (
          turns.map((t) =>
            t.role === "user" ? (
              <div key={t.id} className="flex justify-end">
                <div className="max-w-[86%] text-xs leading-relaxed text-white bg-accent px-3.5 py-2 rounded-2xl rounded-tr-sm shadow-sm whitespace-pre-wrap break-words">
                  {t.content}
                </div>
              </div>
            ) : (
              <div key={t.id} className="space-y-2">
                <div className="bg-paper/45 border border-rule/80 rounded-2xl rounded-tl-sm p-3 space-y-2">
                  {t.thinkingText && <ThinkingProcessBlock thinkingText={t.thinkingText} compact />}
                  {t.content ? (
                    <MarkdownWithCitations
                      content={t.content}
                      citations={[]}
                      onLocateCitation={() => {}}
                      compact
                    />
                  ) : t.status === "streaming" ? (
                    <div className="text-xs text-ink-2">正在阅读笔记并思考…</div>
                  ) : (
                    <div className="text-xs text-ink-2">（未生成有效内容，请重试）</div>
                  )}
                  {t.status === "complete" && t.content && (
                    <div className="pt-2 border-t border-rule/60 flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2">
                        {activeNote && (
                          <button
                            type="button"
                            disabled={Boolean(busyActionId) || appendedIds[t.id]}
                            onClick={() => handleAppend(t)}
                            className={`inline-flex items-center gap-1 text-[11px] whitespace-nowrap ${
                              appendedIds[t.id]
                                ? "text-accent font-medium"
                                : "text-ink-2 hover:text-accent"
                            }`}
                            title="将这段讨论内容追加到当前笔记末尾"
                          >
                            {appendedIds[t.id] ? (
                              <Check className="w-3 h-3 shrink-0" />
                            ) : (
                              <ListPlus className="w-3 h-3 shrink-0" />
                            )}
                            <span>{appendedIds[t.id] ? "已追加到当前笔记" : "追加到当前笔记"}</span>
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={Boolean(busyActionId) || createdIds[t.id]}
                          onClick={() => handleCreateNew(t)}
                          className={`inline-flex items-center gap-1 text-[11px] whitespace-nowrap ${
                            createdIds[t.id]
                              ? "text-accent font-medium"
                              : "text-ink-2 hover:text-accent"
                          }`}
                          title="将这段讨论存为一篇新笔记"
                        >
                          {createdIds[t.id] ? (
                            <Check className="w-3 h-3 shrink-0" />
                          ) : (
                            <FilePlus2 className="w-3 h-3 shrink-0" />
                          )}
                          <span>{createdIds[t.id] ? "已存为新笔记" : "存为新笔记"}</span>
                        </button>
                      </div>
                      {t.modelName && (
                        <span className="font-mono text-[10px] text-ink-2/80 truncate">
                          {t.modelName}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )
          )
        )}
        <div ref={scrollEndRef} />
      </div>

      {/* Bottom composer aligned with QaPanel / ChatPage */}
      <div className="p-3 border-t border-rule bg-sheet shrink-0">
        <div className="border border-rule rounded-xl bg-[#f8fafc] focus-within:border-accent focus-within:bg-sheet transition-colors shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
          <textarea
            ref={textareaRef}
            rows={3}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="针对笔记提问、讨论想法或让 AI 帮你想下一步…（Enter 发送，Shift+Enter 换行）"
            className="w-full px-3 pt-2.5 pb-1.5 bg-transparent text-xs leading-relaxed text-ink resize-none focus:outline-none placeholder:text-slate-400"
          />
          <div className="px-2.5 py-1.5 border-t border-rule/60 flex items-center justify-between gap-2">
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
  );
}
