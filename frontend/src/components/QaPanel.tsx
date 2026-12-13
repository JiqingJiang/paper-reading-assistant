import { useEffect, useRef, useState } from "react";
import { Send, ThumbsUp, ThumbsDown, AlertTriangle, ChevronDown, ChevronRight } from "lucide-react";
import {
  api,
  type CitationItem,
  type SentenceVerdictItem,
} from "@/api/client";

interface AgentStepItem {
  step_no: number;
  thought: string;
  tool_name: string;
  observation_summary: string;
  latency_ms: number;
}

interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "streaming" | "complete" | "refused" | "error";
  stageText?: string;
  citations: CitationItem[];
  verdicts: SentenceVerdictItem[];
  agentSteps?: AgentStepItem[];
  feedbackGiven?: string;
}

const STAGE_LABELS: Record<string, string> = {
  routing: "正在分析问题复杂度…",
  planning: "正在制定研究检索计划…",
  rewriting: "正在理解上下文…",
  retrieving: "正在查找相关段落…",
  generating: "正在整理回答…",
  verifying: "正在核对引用…",
};

interface Props {
  paperId: string;
  paperTitle: string;
  onLocateCitation: (citation: CitationItem) => void;
}

export function QaPanel({ paperId, paperTitle, onLocateCitation }: Props) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"auto" | "fast" | "agentic">("auto");
  const [sending, setSending] = useState(false);
  const [openSources, setOpenSources] = useState<Record<string, boolean>>({});
  const [openTimeline, setOpenTimeline] = useState<Record<string, boolean>>({});
  const textareaRef = useRef<HTMLTextAreaElement>(null);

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

  const ensureSession = async (): Promise<string> => {
    if (sessionId) return sessionId;
    const sess = await api.createChatSession({
      title: paperTitle.slice(0, 40) || "单篇研读",
      scope_type: "paper",
      scope_ids: [paperId],
      settings: { mode },
    });
    setSessionId(sess.id);
    return sess.id;
  };

  const handleSend = async (customPrompt?: string, allowGeneral = false) => {
    const question = (customPrompt ?? input).trim();
    if (!question || sending) return;
    if (!customPrompt) setInput("");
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
      const sid = await ensureSession();
      await api.streamChatMessage(
        sid,
        { content: question, mode, allow_general_knowledge: allowGeneral },
        (event, data) => {
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== asstMsgId) return m;
              if (event === "status") {
                const st = String(data.stage ?? "");
                return { ...m, stageText: STAGE_LABELS[st] || st };
              }
              if (event === "agent_step") {
                const step = data as unknown as AgentStepItem;
                return { ...m, agentSteps: [...(m.agentSteps ?? []), step] };
              }
              if (event === "token") {
                return { ...m, content: m.content + String(data.text ?? "") };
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
                return {
                  ...m,
                  id: String(data.message_id ?? m.id),
                  status: m.status === "refused" ? "refused" : "complete",
                  stageText: undefined,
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

  const renderCitedContent = (msg: UiMessage) => {
    const citMap = new Map(msg.citations.map((c) => [c.id, c]));
    const hasUnsupported = msg.verdicts.some((v) => v.label === "unsupported");
    const hasPartial = msg.verdicts.some((v) => v.label === "partial");
    const parts = msg.content.split(/(\[\d+\])/g);

    return (
      <div className="reading-prose text-[15px] text-ink whitespace-pre-wrap">
        {parts.map((part, idx) => {
          const match = part.match(/^\[(\d+)\]$/);
          if (!match) return <span key={idx}>{part}</span>;
          const num = Number(match[1]);
          const cit = citMap.get(num);
          const chipClass = hasUnsupported
            ? "bg-[#fef3f2] text-unsupported border-unsupported/40"
            : hasPartial
              ? "bg-[#fdf6e7] text-partial border-partial/40"
              : "bg-[#e9f1ee] text-accent border-accent/30";
          return (
            <button
              key={idx}
              type="button"
              onClick={() => cit && onLocateCitation(cit)}
              title={
                cit
                  ? `[${num}] ${cit.paper_short} · p.${(cit.page_start ?? 0) + 1}\n${cit.snippet}`
                  : `引用 ${num}`
              }
              className={`inline-flex items-center justify-center align-super text-[11px] leading-none px-1.5 py-0.5 mx-0.5 rounded-[4px] border font-sans font-medium hover:opacity-80 ${chipClass}`}
            >
              {num}
            </button>
          );
        })}
      </div>
    );
  };

  return (
    <div className="h-full flex flex-col">
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.length === 0 && (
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
        )}

        {messages.map((msg) => (
          <div key={msg.id} className="space-y-1.5">
            {msg.role === "user" ? (
              <div className="text-xs font-medium text-ink bg-paper px-3 py-2 rounded-[6px] border border-rule">
                问：{msg.content}
              </div>
            ) : (
              <div className="space-y-2">
                {/* Collapsible Agentic research timeline (FR-18) */}
                {msg.agentSteps && msg.agentSteps.length > 0 && (
                  <div className="border border-rule rounded-[6px] bg-paper/50 text-xs">
                    <button
                      type="button"
                      onClick={() =>
                        setOpenTimeline((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                      }
                      className="w-full px-2.5 py-1.5 flex items-center justify-between text-ink-2 hover:text-ink"
                    >
                      <span>已执行 {msg.agentSteps.length} 步深度研究</span>
                      {openTimeline[msg.id] ? (
                        <ChevronDown className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5" />
                      )}
                    </button>
                    {openTimeline[msg.id] && (
                      <div className="px-2.5 pb-2 space-y-1.5 border-t border-rule pt-1.5">
                        {msg.agentSteps.map((st) => (
                          <div key={st.step_no} className="text-[11px] text-ink-2">
                            <span className="font-medium text-ink">
                              {st.step_no}. {st.tool_name}
                            </span>{" "}
                            · {st.observation_summary} ({st.latency_ms}ms)
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {msg.stageText && (
                  <div className="text-xs text-ink-2">{msg.stageText}</div>
                )}

                {msg.content && renderCitedContent(msg)}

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
                          <div className="mt-1.5 space-y-1">
                            {msg.citations.map((c) => (
                              <button
                                key={c.id}
                                type="button"
                                onClick={() => onLocateCitation(c)}
                                className="w-full text-left p-2 rounded-[6px] bg-paper hover:bg-[#e9f1ee]/60 border border-rule text-xs"
                              >
                                <div className="font-medium text-ink">
                                  [{c.id}] {c.paper_short} · 第 {(c.page_start ?? 0) + 1} 页
                                  {c.section_path?.length ? ` · ${c.section_path.join(" > ")}` : ""}
                                </div>
                                <div className="text-ink-2 line-clamp-2 mt-0.5">{c.snippet}</div>
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    <div className="flex items-center gap-2 text-xs text-ink-2">
                      <button
                        type="button"
                        onClick={() => api.submitFeedback(msg.id, "up")}
                        className="inline-flex items-center gap-1 hover:text-accent"
                        title="有帮助"
                      >
                        <ThumbsUp className="w-3.5 h-3.5" />
                        <span>有用</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => api.submitFeedback(msg.id, "down")}
                        className="inline-flex items-center gap-1 hover:text-ink"
                        title="无帮助"
                      >
                        <ThumbsDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => api.submitFeedback(msg.id, "citation_error")}
                        className="inline-flex items-center gap-1 hover:text-unsupported"
                        title="反馈引用有误"
                      >
                        <AlertTriangle className="w-3.5 h-3.5" />
                        <span>引用有误</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Input box */}
      <div className="p-3 border-t border-rule bg-sheet shrink-0">
        <div className="border border-rule rounded-[8px] bg-paper/40 focus-within:border-accent">
          <textarea
            ref={textareaRef}
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="问这篇论文…（Cmd/Ctrl+Enter 发送）"
            className="w-full px-3 py-2 bg-transparent text-sm text-ink resize-none focus:outline-none"
          />
          <div className="px-2.5 py-1.5 flex items-center justify-between border-t border-rule/60">
            <div className="flex items-center gap-1 text-[11px]">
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
                  className={`px-2 py-0.5 rounded-[4px] ${
                    mode === mKey
                      ? "bg-[#e9f1ee] text-accent font-medium"
                      : "text-ink-2 hover:text-ink"
                  }`}
                >
                  {mLabel}
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={sending || !input.trim()}
              onClick={() => handleSend()}
              className="inline-flex items-center gap-1 px-3 py-1 rounded-[6px] bg-accent hover:bg-[#1c463b] text-white text-xs font-medium disabled:opacity-40"
            >
              <Send className="w-3 h-3" />
              <span>发送</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
