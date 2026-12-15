import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AtSign,
  Copy,
  MessageSquareText,
  Pencil,
  Plus,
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
    setName(asCopy ? `${m.name}（自定义）` : m.name);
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

  const saving = createMutation.isPending || updateMutation.isPending;

  return (
    <div className="h-full flex bg-paper">
      {/* Left list column */}
      <aside className="w-80 border-r border-rule bg-sheet flex flex-col shrink-0">
        <div className="p-3.5 border-b border-rule space-y-2.5">
          <div className="flex items-center justify-between">
            <h1 className="text-sm font-semibold text-ink">
              方法论 Prompt 库（{allMethodologies.length}）
            </h1>
            <button
              type="button"
              onClick={startCreate}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[5px] bg-accent text-white text-xs font-medium hover:bg-accent-hover"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>新建</span>
            </button>
          </div>

          <p className="text-[11px] text-ink-2 leading-relaxed">
            像 Skill 一样管理科研方法论：对话中输入 <code className="px-1 py-0.5 rounded bg-paper border border-rule text-accent">@名称</code> 主动调用，或由 AI 自动检索导入。
          </p>

          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索方法论名称、描述或步骤…"
            className="w-full px-2.5 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-xs"
          />

          <div className="flex items-center gap-1 text-[11px]">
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
                className={`flex-1 py-1 rounded-[5px] font-medium ${
                  scopeFilter === k
                    ? "bg-accent-soft text-accent"
                    : "text-ink-2 hover:bg-paper hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2.5 space-y-1.5">
          {filtered.length === 0 ? (
            <p className="text-xs text-ink-2 text-center py-8">未找到匹配的方法论模板</p>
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
                  className={`w-full text-left p-2.5 rounded-[6px] border transition-colors ${
                    isSelected
                      ? "border-accent/50 bg-accent-soft/70"
                      : "border-transparent hover:bg-paper"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-ink truncate">{m.name}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-paper border border-rule text-ink-2 shrink-0">
                      {m.is_builtin ? "内置" : "自定义"}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 text-[11px] text-ink-2">
                    <span className="text-accent font-mono truncate">@{m.name}</span>
                    <span>· {SCOPE_LABELS[m.scope]}</span>
                    <span>· {m.steps.length} 步</span>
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
            <header className="h-12 px-6 border-b border-rule bg-sheet flex items-center justify-between gap-4 shrink-0">
              <div className="flex items-center gap-2 min-w-0">
                <h2 className="text-sm font-semibold text-ink truncate">{active.name}</h2>
                <span className="px-2 py-0.5 rounded-[4px] bg-accent-soft text-accent text-[11px] font-medium shrink-0">
                  {SCOPE_LABELS[active.scope]}
                </span>
                <span className="px-2 py-0.5 rounded-[4px] bg-paper border border-rule text-ink-2 text-[11px] shrink-0">
                  推荐模式：{MODE_LABELS[active.recommended_mode]}
                </span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() =>
                    navigate("/chat", { state: { methodologyId: active.id } })
                  }
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium"
                >
                  <MessageSquareText className="w-3.5 h-3.5" />
                  <span>去对话中使用</span>
                </button>
                {active.is_builtin ? (
                  <button
                    type="button"
                    onClick={() => {
                      loadIntoForm(active, true);
                      setMode("create");
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
                    title="复制此内置模板为可编辑的自定义方法论"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    <span>复制为自定义</span>
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        loadIntoForm(active, false);
                        setMode("edit");
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                      <span>编辑</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => deleteMutation.mutate(active.id)}
                      className="p-1.5 rounded-[6px] border border-rule text-ink-2 hover:text-unsupported"
                      title="删除自定义方法论"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </>
                )}
              </div>
            </header>

            <div className="flex-1 overflow-y-auto p-6">
              <div className="max-w-3xl mx-auto space-y-5">
                <div className="p-3.5 rounded-[8px] border border-accent/25 bg-accent-soft/55 flex flex-wrap items-center gap-3 text-xs text-ink">
                  <span className="inline-flex items-center gap-1 font-medium text-accent">
                    <AtSign className="w-3.5 h-3.5" />
                    <span>主动调用：</span>
                  </span>
                  <span>
                    在单篇研读或跨篇对话输入框输入{" "}
                    <code className="px-1.5 py-0.5 rounded bg-sheet border border-accent/30 text-accent font-mono">
                      @{active.name}
                    </code>{" "}
                    即可一键展开全部步骤；
                  </span>
                  <span className="inline-flex items-center gap-1 text-ink-2">
                    <Sparkles className="w-3.5 h-3.5 text-accent" />
                    <span>AI 也会在识别到匹配意图时自动导入此方法论</span>
                  </span>
                </div>

                {active.description && (
                  <p className="text-sm text-ink leading-relaxed">{active.description}</p>
                )}

                <div className="bg-sheet border border-rule rounded-[8px] p-5 space-y-3">
                  <div className="text-xs font-semibold text-ink">
                    结构化追问步骤（共 {active.steps.length} 步）
                  </div>
                  <div className="space-y-2.5">
                    {active.steps.map((st, idx) => (
                      <div
                        key={idx}
                        className="p-3 rounded-[6px] border border-rule/80 bg-paper/40 space-y-1"
                      >
                        <div className="text-xs font-semibold text-ink">{st.title}</div>
                        <div className="text-xs text-ink-2 leading-relaxed">{st.question}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {active.system_hint && (
                  <div className="bg-sheet border border-rule rounded-[8px] p-4 space-y-1.5">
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
            <header className="h-12 px-6 border-b border-rule bg-sheet flex items-center justify-between shrink-0">
              <h2 className="text-sm font-semibold text-ink">
                {mode === "create" ? "新建自定义方法论 Prompt" : `编辑方法论：${active?.name ?? ""}`}
              </h2>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setMode("view")}
                  className="px-3 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() =>
                    mode === "create" ? createMutation.mutate() : updateMutation.mutate()
                  }
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-40"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>{saving ? "保存中…" : "保存方法论"}</span>
                </button>
              </div>
            </header>

            <div className="flex-1 overflow-y-auto p-6">
              <div className="max-w-3xl mx-auto space-y-4">
                {errorMsg && (
                  <div className="px-3 py-2 rounded-[6px] border border-unsupported/40 bg-red-50 text-xs text-unsupported">
                    {errorMsg}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 bg-sheet border border-rule rounded-[8px] p-4">
                  <div className="sm:col-span-1">
                    <label className="block text-[11px] text-ink-2 mb-1">名称（用于 @调用）*</label>
                    <input
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="例如：模拟电路收敛性审计"
                      className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-ink-2 mb-1">适用范围</label>
                    <select
                      value={scope}
                      onChange={(e) => setScope(e.target.value as "paper" | "multi" | "both")}
                      className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                    >
                      <option value="both">单篇 + 跨篇通用</option>
                      <option value="paper">仅单篇研读</option>
                      <option value="multi">仅跨篇研究</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] text-ink-2 mb-1">推荐执行模式</label>
                    <select
                      value={recommendedMode}
                      onChange={(e) =>
                        setRecommendedMode(e.target.value as "auto" | "fast" | "agentic")
                      }
                      className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                    >
                      <option value="auto">自动</option>
                      <option value="fast">快速</option>
                      <option value="agentic">深度研究</option>
                    </select>
                  </div>
                </div>

                <div className="bg-sheet border border-rule rounded-[8px] p-4 space-y-3">
                  <div>
                    <label className="block text-[11px] text-ink-2 mb-1">简介（帮助 AI 识别适用场景）</label>
                    <input
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="一句话说明这个方法论解决什么科研问题"
                      className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <label className="text-[11px] text-ink-2">结构化追问步骤 *</label>
                      <button
                        type="button"
                        onClick={() =>
                          setSteps((prev) => [
                            ...prev,
                            { title: `${prev.length + 1}. `, question: "" },
                          ])
                        }
                        className="inline-flex items-center gap-1 text-[11px] text-accent hover:underline"
                      >
                        <Plus className="w-3 h-3" />
                        <span>添加步骤</span>
                      </button>
                    </div>
                    <div className="space-y-2">
                      {steps.map((st, idx) => (
                        <div
                          key={idx}
                          className="p-2.5 rounded-[6px] border border-rule bg-paper/40 space-y-1.5"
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
                              className="flex-1 px-2 py-1 text-xs border border-rule rounded-[5px] bg-sheet"
                            />
                            {steps.length > 1 && (
                              <button
                                type="button"
                                onClick={() =>
                                  setSteps((prev) => prev.filter((_, i) => i !== idx))
                                }
                                className="p-1 text-ink-2 hover:text-unsupported"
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
                            className="w-full px-2 py-1.5 text-xs border border-rule rounded-[5px] bg-sheet resize-y"
                          />
                        </div>
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] text-ink-2 mb-1">
                      系统执行约束（可选，注入 System Prompt）
                    </label>
                    <textarea
                      rows={3}
                      value={systemHint}
                      onChange={(e) => setSystemHint(e.target.value)}
                      placeholder="例如：输出 Markdown 对比表格，并严格区分原文事实 [n] 与批判推演"
                      className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40 resize-y"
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
