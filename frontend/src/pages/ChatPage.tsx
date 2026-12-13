import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Send } from "lucide-react";
import { api, type CitationItem } from "@/api/client";

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: CitationItem[];
  stepsCount: number;
}

export function ChatPage() {
  const { data: papersData } = useQuery({
    queryKey: ["papers", { page_size: 100 }],
    queryFn: () => api.listPapers({ page_size: 100 }),
  });
  const papers = papersData?.items ?? [];

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"auto" | "fast" | "agentic">("auto");
  const [sending, setSending] = useState(false);
  const [activeCitations, setActiveCitations] = useState<CitationItem[]>([]);

  const togglePaper = (id: string) => {
    setSessionId(null);
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleSend = async () => {
    const q = input.trim();
    if (!q || sending) return;
    setInput("");
    setSending(true);
    const scopeIds = selectedIds.length > 0 ? selectedIds : papers.slice(0, 5).map((p) => p.id);
    const asstId = `a-${Date.now()}`;
    setTurns((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: "user", content: q, citations: [], stepsCount: 0 },
      { id: asstId, role: "assistant", content: "", citations: [], stepsCount: 0 },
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
      }
      await api.streamChatMessage(sid, { content: q, mode }, (ev, data) => {
        setTurns((prev) =>
          prev.map((t) => {
            if (t.id !== asstId) return t;
            if (ev === "token") return { ...t, content: t.content + String(data.text ?? "") };
            if (ev === "agent_step") return { ...t, stepsCount: t.stepsCount + 1 };
            if (ev === "citations") {
              const cits = (data.citations as CitationItem[]) ?? [];
              setActiveCitations(cits);
              return { ...t, citations: cits };
            }
            if (ev === "refusal") return { ...t, content: String(data.reason ?? "") };
            return t;
          })
        );
      });
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="h-full flex bg-paper">
      {/* Left: Scope selector */}
      <aside className="w-64 border-r border-rule bg-sheet p-4 overflow-y-auto shrink-0">
        <h2 className="text-sm font-semibold text-ink mb-1">对话文献范围</h2>
        <p className="text-xs text-ink-2 mb-3">不勾选时默认检索最近 5 篇论文</p>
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
      </aside>

      {/* Center: Conversation */}
      <section className="flex-1 flex flex-col min-w-0">
        <header className="h-12 px-6 border-b border-rule bg-sheet flex items-center justify-between">
          <h1 className="text-sm font-semibold text-ink">跨篇学术对话</h1>
          <div className="flex items-center gap-1 text-xs">
            {(["auto", "fast", "agentic"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className={`px-2.5 py-1 rounded-[6px] ${
                  mode === m ? "bg-[#e9f1ee] text-accent font-medium" : "text-ink-2 hover:text-ink"
                }`}
              >
                {m === "auto" ? "自动" : m === "fast" ? "快速" : "深度研究"}
              </button>
            ))}
          </div>
        </header>

        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {turns.length === 0 ? (
            <div className="max-w-lg mx-auto py-16 text-center text-sm text-ink-2">
              选择左侧论文后即可发起跨篇比较、方法梳理或表格数值分析。
            </div>
          ) : (
            turns.map((t) => (
              <div key={t.id} className="max-w-3xl">
                {t.role === "user" ? (
                  <div className="inline-block px-3.5 py-2 rounded-[8px] bg-sheet border border-rule text-sm text-ink font-medium">
                    {t.content}
                  </div>
                ) : (
                  <div className="bg-sheet border border-rule rounded-[8px] p-4 space-y-2">
                    {t.stepsCount > 0 && (
                      <div className="text-xs text-accent">
                        深度研究已执行 {t.stepsCount} 步学术工具调用
                      </div>
                    )}
                    <div className="reading-prose text-ink whitespace-pre-wrap">
                      {t.content || "正在检索与综合证据…"}
                    </div>
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        <div className="p-4 border-t border-rule bg-sheet">
          <div className="max-w-3xl flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleSend()}
              placeholder="输入跨篇研究问题…"
              className="flex-1 px-3 py-2 border border-rule rounded-[6px] bg-paper/40 text-sm"
            />
            <button
              type="button"
              disabled={sending || !input.trim()}
              onClick={handleSend}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[6px] bg-accent text-white text-sm font-medium disabled:opacity-40"
            >
              <Send className="w-4 h-4" />
              <span>发送</span>
            </button>
          </div>
        </div>
      </section>

      {/* Right: Cited sources panel */}
      <aside className="w-80 border-l border-rule bg-sheet p-4 overflow-y-auto shrink-0 hidden xl:block">
        <h2 className="text-sm font-semibold text-ink mb-3">引用来源预览</h2>
        {activeCitations.length === 0 ? (
          <p className="text-xs text-ink-2">提问后此处展示所有被引用论文及页码定位入口。</p>
        ) : (
          <div className="space-y-2.5">
            {activeCitations.map((c) => (
              <Link
                key={c.id}
                to={`/papers/${c.paper_id}`}
                className="block p-3 rounded-[6px] border border-rule bg-paper/40 hover:border-accent text-xs space-y-1"
              >
                <div className="font-medium text-accent">
                  [{c.id}] {c.paper_short} · 第 {(c.page_start ?? 0) + 1} 页
                </div>
                <p className="text-ink-2 line-clamp-3">{c.snippet}</p>
              </Link>
            ))}
          </div>
        )}
      </aside>
    </div>
  );
}
