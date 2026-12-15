import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AtSign,
  Copy,
  MessageSquareText,
  Pencil,
  Plus,
  RotateCcw,
  Save,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api, type MethodologyPublic, type MethodologyStep } from "@/api/client";

const SCOPE_LABELS: Record<"paper" | "multi" | "both", string> = {
  paper: "单篇研读",
  multi: "跨篇研究",
  both: "通用",
};

const MODE_LABELS: Record<"auto" | "fast" | "agentic", string> = {
  auto: "自动",
  fast: "快速",
  agentic: "深度研究",
};

export function MethodologiesPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();

  const [search, setSearch] = useState("");
  const [scopeFilter, setScopeFilter] = useState<"all" | "paper" | "multi">("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mode, setMode] = useState<"view" | "create" | "edit">("view");

  // Form state
  const [name, setName] = useState("");
  const [scope, setScope] = useState<"paper" | "multi" | "both">("both");
  const [recommendedMode, setRecommendedMode] = useState<"auto" | "fast" | "agentic">("auto");
  const [description, setDescription] = useState("");
  const [defaultPrompt, setDefaultPrompt] = useState("");
  const [systemHint, setSystemHint] = useState("");
  const [steps, setSteps] = useState<MethodologyStep[]>([{ title: "1. ", question: "" }]);
  const [errorMsg, setErrorMsg] = useState("");

  const { data: allMethodologies = [] } = useQuery({
    queryKey: ["methodologies", "all"],
    queryFn: () => api.listMethodologies("all"),
  });

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allMethodologies.filter((m) => {
      if (scopeFilter !== "all" && m.scope !== scopeFilter && m.scope !== "both") return false;
      if (!q) return true;
      return (
        m.name.toLowerCase().includes(q) ||
        m.description.toLowerCase().includes(q) ||
        m.steps.some(
          (s) => s.title.toLowerCase().includes(q) || s.question.toLowerCase().includes(q)
        )
      );
    });
  }, [allMethodologies, scopeFilter, search]);

  const active = useMemo(
    () =>
      mode === "create"
        ? null
        : filtered.find((m) => m.id === selectedId) ?? filtered[0] ?? null,
    [filtered, mode, selectedId]
  );

  useEffect(() => {
    if (mode === "view" && active) {
      setSelectedId(active.id);
    }
  }, [active, mode]);

  const loadIntoForm = (m: MethodologyPublic, asCopy = false) => {
    setName(asCopy ? `${m.name}（副本）` : m.name);
    setScope(m.scope);
    setRecommendedMode(m.recommended_mode);
    setDescription(m.description);
    setDefaultPrompt(m.default_prompt);
    setSystemHint(m.system_hint);
    setSteps(
      m.steps.length > 0
        ? m.steps.map((s) => ({ title: s.title, question: s.question }))
        : [{ title: "1. ", question: "" }]
    );
    setErrorMsg("");
  };

  const startCreate = () => {
    setMode("create");
    setName("");
    setScope("both");
    setRecommendedMode("auto");
    setDescription("");
    setDefaultPrompt("");
    setSystemHint("");
    setSteps([
      { title: "1. 核心问题", question: "" },
      { title: "2. 关键机制", question: "" },
    ]);
    setErrorMsg("");
  };

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["methodologies"] });
  };

  const createMutation = useMutation({
    mutationFn: () => {
      const cleanSteps = steps
        .map((s) => ({ title: s.title.trim(), question: s.question.trim() }))
        .filter((s) => s.title && s.question);
      if (!name.trim()) throw new Error("请填写方法论名称");
      if (cleanSteps.length === 0) throw new Error("请至少填写一条完整的分析步骤");
      return api.createMethodology({
        name: name.trim(),
        scope,
        recommended_mode: recommendedMode,
        description: description.trim(),
        default_prompt: defaultPrompt.trim(),
        system_hint: systemHint.trim(),
        steps: cleanSteps,
      });
    },
    onSuccess: (created) => {
      invalidateAll();
      setSelectedId(created.id);
      setMode("view");
      setErrorMsg("");
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "保存失败"),
  });

  const updateMutation = useMutation({
    mutationFn: () => {
      if (!active) throw new Error("未选择方法论");
      const cleanSteps = steps
        .map((s) => ({ title: s.title.trim(), question: s.question.trim() }))
        .filter((s) => s.title && s.question);
      if (!name.trim()) throw new Error("请填写方法论名称");
      if (cleanSteps.length === 0) throw new Error("请至少填写一条完整的分析步骤");
      return api.updateMethodology(active.id, {
        name: name.trim(),
        scope,
        recommended_mode: recommendedMode,
        description: description.trim(),
        default_prompt: defaultPrompt.trim(),
        system_hint: systemHint.trim(),
        steps: cleanSteps,
      });
    },
    onSuccess: () => {
      invalidateAll();
      setMode("view");
      setErrorMsg("");
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "更新失败"),
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteMethodology,
    onSuccess: () => {
      invalidateAll();
      setSelectedId(null);
      setMode("view");
    },
  });

  const restoreMutation = useMutation({
    mutationFn: api.restoreDefaultMethodologies,
    onSuccess: () => {
      invalidateAll();
    },
  });

  const saving = createMutation.isPending || updateMutation.isPending;

  return (
    <div className="h-full flex bg-paper">
      {/* Left list column */}
      <aside className="w-[332px] border-r border-rule/80 bg-sheet flex flex-col shrink-0">
        <div className="p-4 border-b border-rule/80 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h1 className="text-[15px] font-bold tracking-tight text-ink whitespace-nowrap">
              方法论模板（{allMethodologies.length}）
            </h1>
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                disabled={restoreMutation.isPending}
                onClick={() => restoreMutation.mutate()}
                title="恢复被删除的默认方法论模板"
                className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-rule bg-paper/70 hover:bg-paper text-ink-2 hover:text-ink text-[11px] font-medium whitespace-nowrap transition-colors disabled:opacity-50"
              >
                <RotateCcw className="w-3 h-3 shrink-0" />
                <span>恢复默认</span>
              </button>
              <button
                type="button"
                onClick={startCreate}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg saas-brand-gradient hover:brightness-105 text-white text-xs font-semibold shadow-btn-primary whitespace-nowrap transition-all"
              >
                <Plus className="w-3.5 h-3.5 shrink-0" />
                <span>新建</span>
              </button>
            </div>
          </div>

          <p className="text-[11.5px] text-ink-2 leading-relaxed">
            所有模板均可自由增删改。对话中输入{" "}
            <code className="px-1.5 py-0.5 rounded-md bg-paper border border-rule text-accent font-mono text-[11px]">
              @名称
            </code>{" "}
            即可调用，或由 AI 自动匹配。
          </p>

          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索方法论名称、描述或步骤…"
            className="w-full px-3 py-2 border border-rule rounded-xl bg-paper/60 text-xs focus:outline-none focus:bg-sheet focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
          />

          <div className="grid grid-cols-3 gap-1 p-1 rounded-xl bg-paper border border-rule/70 text-[11.5px]">
            {(
              [
                ["all", "全部"],
                ["paper", "单篇"],
                ["multi", "跨篇"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setScopeFilter(k)}
                className={`py-1.5 rounded-lg font-medium whitespace-nowrap transition-all ${
                  scopeFilter === k
                    ? "bg-sheet text-accent shadow-sm"
                    : "text-ink-2 hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-3 space-y-2">
          {filtered.length === 0 ? (
            <div className="text-xs text-ink-2 text-center py-10 px-4 space-y-2">
              <p>未找到匹配的方法论模板</p>
              {allMethodologies.length === 0 && (
                <button
                  type="button"
                  onClick={() => restoreMutation.mutate()}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-rule bg-paper text-accent font-medium hover:bg-accent-soft"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>一键恢复默认模板</span>
                </button>
              )}
            </div>
          ) : (
            filtered.map((m) => {
              const isSelected = mode !== "create" && active?.id === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => {
                    setSelectedId(m.id);
                    setMode("view");
                  }}
                  className={`w-full text-left p-3 rounded-xl border transition-all ${
                    isSelected
                      ? "border-accent/45 bg-accent-soft/75 shadow-[0_2px_10px_rgba(59,91,255,0.08)]"
                      : "border-rule/60 bg-sheet hover:border-rule hover:bg-paper/60"
                  }`}
                >
                  <div className="text-[13px] font-semibold text-ink truncate" title={m.name}>
                    {m.name}
                  </div>
                  <div
                    className="mt-1 text-[11px] text-accent font-mono truncate"
                    title={`@${m.name}`}
                  >
                    @{m.name}
                  </div>
                  <div className="mt-2 flex items-center gap-1.5 flex-wrap">
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-paper border border-rule/80 text-[10.5px] font-medium text-ink-2 whitespace-nowrap shrink-0">
                      {SCOPE_LABELS[m.scope]}
                    </span>
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-paper border border-rule/80 text-[10.5px] font-medium text-ink-2 whitespace-nowrap shrink-0">
                      {m.steps.length} 步
                    </span>
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-paper border border-rule/80 text-[10.5px] text-ink-2/90 whitespace-nowrap shrink-0">
                      {MODE_LABELS[m.recommended_mode]}
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      {/* Right detail / editor column */}
      <main className="flex-1 min-w-0 flex flex-col">
        {mode === "view" && active ? (
          <>
            <header className="h-14 px-6 border-b border-rule/80 bg-sheet flex items-center justify-between gap-4 shrink-0">
              <div className="flex items-center gap-2 min-w-0">
                <h2 className="text-[15px] font-bold text-ink truncate">{active.name}</h2>
                <span className="px-2.5 py-0.5 rounded-full bg-accent-soft text-accent text-[11px] font-medium whitespace-nowrap shrink-0">
                  {SCOPE_LABELS[active.scope]}
                </span>
                <span className="px-2.5 py-0.5 rounded-full bg-paper border border-rule text-ink-2 text-[11px] whitespace-nowrap shrink-0">
                  推荐：{MODE_LABELS[active.recommended_mode]}
                </span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() =>
                    navigate("/chat", { state: { methodologyId: active.id } })
                  }
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl saas-brand-gradient hover:brightness-105 text-white text-xs font-semibold shadow-btn-primary whitespace-nowrap transition-all"
                >
                  <MessageSquareText className="w-3.5 h-3.5" />
                  <span>在会话中使用</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    loadIntoForm(active, false);
                    setMode("edit");
                  }}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-rule bg-sheet hover:bg-paper text-xs font-medium text-ink whitespace-nowrap transition-colors"
                >
                  <Pencil className="w-3.5 h-3.5" />
                  <span>编辑</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    loadIntoForm(active, true);
                    setMode("create");
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl border border-rule bg-sheet hover:bg-paper text-xs text-ink-2 hover:text-ink whitespace-nowrap transition-colors"
                  title="复制为新模板"
                >
                  <Copy className="w-3.5 h-3.5" />
                  <span>复制</span>
                </button>
                <button
                  type="button"
                  disabled={deleteMutation.isPending}
                  onClick={() => deleteMutation.mutate(active.id)}
                  className="p-2 rounded-xl border border-rule bg-sheet text-ink-2 hover:text-unsupported hover:border-unsupported/40 hover:bg-red-50/50 transition-colors"
                  title="删除此方法论模板"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </header>

            <div className="flex-1 overflow-y-auto p-6">
              <div className="max-w-3xl mx-auto space-y-5">
                <div className="p-4 rounded-2xl border border-accent/20 bg-accent-soft/55 flex flex-wrap items-center gap-2.5 text-xs text-ink">
                  <span className="inline-flex items-center gap-1 font-semibold text-accent whitespace-nowrap">
                    <AtSign className="w-3.5 h-3.5" />
                    <span>快捷调用</span>
                  </span>
                  <span>
                    在研究会话或论文阅读右侧对话中输入{" "}
                    <code className="px-1.5 py-0.5 rounded-md bg-sheet border border-accent/25 text-accent font-mono">
                      @{active.name}
                    </code>{" "}
                    即可一键展开全部步骤
                  </span>
                  <span className="inline-flex items-center gap-1 text-ink-2">
                    <Sparkles className="w-3.5 h-3.5 text-accent shrink-0" />
                    <span>也支持意图自动匹配</span>
                  </span>
                </div>

                {active.description && (
                  <p className="text-sm text-ink leading-relaxed">{active.description}</p>
                )}

                <div className="bg-sheet border border-rule/80 rounded-2xl shadow-card p-5 space-y-3">
                  <div className="text-xs font-semibold text-ink">
                    结构化追问步骤（共 {active.steps.length} 步）
                  </div>
                  <div className="space-y-2.5">
                    {active.steps.map((st, idx) => (
                      <div
                        key={idx}
                        className="p-3.5 rounded-xl border border-rule/75 bg-paper/45 space-y-1"
                      >
                        <div className="text-xs font-semibold text-ink">{st.title}</div>
                        <div className="text-xs text-ink-2 leading-relaxed">{st.question}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {active.system_hint && (
                  <div className="bg-sheet border border-rule/80 rounded-2xl shadow-card p-5 space-y-1.5">
                    <div className="text-xs font-semibold text-ink">系统执行约束（System Hint）</div>
                    <p className="text-xs text-ink-2 leading-relaxed whitespace-pre-wrap">
                      {active.system_hint}
                    </p>
                  </div>
                )}
              </div>
            </div>
          </>
        ) : (
          <>
            <header className="h-14 px-6 border-b border-rule/80 bg-sheet flex items-center justify-between shrink-0">
              <h2 className="text-[15px] font-bold text-ink">
                {mode === "create" ? "新建方法论模板" : `编辑方法论：${active?.name ?? ""}`}
              </h2>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setMode("view")}
                  className="px-3.5 py-1.5 rounded-xl border border-rule text-xs text-ink-2 hover:text-ink transition-colors"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() =>
                    mode === "create" ? createMutation.mutate() : updateMutation.mutate()
                  }
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl saas-brand-gradient hover:brightness-105 text-white text-xs font-semibold shadow-btn-primary disabled:opacity-40 transition-all"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>{saving ? "保存中…" : "保存方法论"}</span>
                </button>
              </div>
            </header>

            <div className="flex-1 overflow-y-auto p-6">
              <div className="max-w-3xl mx-auto space-y-4">
                {errorMsg && (
                  <div className="px-3.5 py-2.5 rounded-xl border border-unsupported/40 bg-red-50 text-xs text-unsupported">
                    {errorMsg}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 bg-sheet border border-rule/80 rounded-2xl shadow-card p-4">
                  <div className="sm:col-span-1">
                    <label className="block text-[11px] font-medium text-ink-2 mb-1">
                      名称（用于 @调用）*
                    </label>
                    <input
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="例如：模拟电路收敛性审计"
                      className="w-full px-3 py-2 text-xs border border-rule rounded-xl bg-paper/50 focus:outline-none focus:bg-sheet focus:border-accent"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-ink-2 mb-1">适用范围</label>
                    <select
                      value={scope}
                      onChange={(e) => setScope(e.target.value as "paper" | "multi" | "both")}
                      className="w-full px-3 py-2 text-xs border border-rule rounded-xl bg-paper/50 focus:outline-none focus:bg-sheet focus:border-accent"
                    >
                      <option value="both">单篇 + 跨篇通用</option>
                      <option value="paper">仅单篇研读</option>
                      <option value="multi">仅跨篇研究</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-ink-2 mb-1">推荐执行模式</label>
                    <select
                      value={recommendedMode}
                      onChange={(e) =>
                        setRecommendedMode(e.target.value as "auto" | "fast" | "agentic")
                      }
                      className="w-full px-3 py-2 text-xs border border-rule rounded-xl bg-paper/50 focus:outline-none focus:bg-sheet focus:border-accent"
                    >
                      <option value="auto">自动</option>
                      <option value="fast">快速</option>
                      <option value="agentic">深度研究</option>
                    </select>
                  </div>
                </div>

                <div className="bg-sheet border border-rule/80 rounded-2xl shadow-card p-4 space-y-3.5">
                  <div>
                    <label className="block text-[11px] font-medium text-ink-2 mb-1">
                      简介（帮助 AI 识别适用场景）
                    </label>
                    <input
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="一句话说明这个方法论解决什么科研问题"
                      className="w-full px-3 py-2 text-xs border border-rule rounded-xl bg-paper/50 focus:outline-none focus:bg-sheet focus:border-accent"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <label className="text-[11px] font-medium text-ink-2">结构化追问步骤 *</label>
                      <button
                        type="button"
                        onClick={() =>
                          setSteps((prev) => [
                            ...prev,
                            { title: `${prev.length + 1}. `, question: "" },
                          ])
                        }
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-accent hover:underline"
                      >
                        <Plus className="w-3 h-3" />
                        <span>添加步骤</span>
                      </button>
                    </div>
                    <div className="space-y-2.5">
                      {steps.map((st, idx) => (
                        <div
                          key={idx}
                          className="p-3 rounded-xl border border-rule/80 bg-paper/45 space-y-2"
                        >
                          <div className="flex items-center gap-2">
                            <input
                              value={st.title}
                              onChange={(e) =>
                                setSteps((prev) =>
                                  prev.map((x, i) =>
                                    i === idx ? { ...x, title: e.target.value } : x
                                  )
                                )
                              }
                              placeholder={`步骤 ${idx + 1} 标题`}
                              className="flex-1 px-2.5 py-1.5 text-xs border border-rule rounded-lg bg-sheet focus:outline-none focus:border-accent"
                            />
                            {steps.length > 1 && (
                              <button
                                type="button"
                                onClick={() =>
                                  setSteps((prev) => prev.filter((_, i) => i !== idx))
                                }
                                className="p-1.5 text-ink-2 hover:text-unsupported rounded-lg hover:bg-red-50/50"
                                title="删除步骤"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                          <textarea
                            rows={2}
                            value={st.question}
                            onChange={(e) =>
                              setSteps((prev) =>
                                prev.map((x, i) =>
                                  i === idx ? { ...x, question: e.target.value } : x
                                )
                              )
                            }
                            placeholder="该步骤要让 AI 深入回答的具体问题…"
                            className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-lg bg-sheet resize-y focus:outline-none focus:border-accent"
                          />
                        </div>
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] font-medium text-ink-2 mb-1">
                      系统执行约束（可选，注入 System Prompt）
                    </label>
                    <textarea
                      rows={3}
                      value={systemHint}
                      onChange={(e) => setSystemHint(e.target.value)}
                      placeholder="例如：输出 Markdown 对比表格，并严格区分原文事实 [n] 与批判推演"
                      className="w-full px-3 py-2 text-xs border border-rule rounded-xl bg-paper/50 resize-y focus:outline-none focus:bg-sheet focus:border-accent"
                    />
                  </div>
                </div>
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
