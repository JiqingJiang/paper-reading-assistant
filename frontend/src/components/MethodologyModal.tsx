import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Play, Plus, Trash2, X, Pencil } from "lucide-react";
import { api, type MethodologyPublic, type MethodologyStep } from "@/api/client";

interface Props {
  methodologies: MethodologyPublic[];
  defaultScope: "paper" | "multi";
  onRun: (m: MethodologyPublic, customQuestion?: string) => void;
  onClose: () => void;
}

export function MethodologyModal({ methodologies, defaultScope, onRun, onClose }: Props) {
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<string>(methodologies[0]?.id ?? "");
  const [editing, setEditing] = useState<boolean>(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [customFocus, setCustomFocus] = useState("");

  // Form state for create / edit
  const [name, setName] = useState("");
  const [scope, setScope] = useState<"paper" | "multi" | "both">(defaultScope);
  const [description, setDescription] = useState("");
  const [systemHint, setSystemHint] = useState("");
  const [steps, setSteps] = useState<MethodologyStep[]>([
    { title: "1. 核心问题", question: "" },
    { title: "2. 关键机制", question: "" },
  ]);
  const [error, setError] = useState<string | null>(null);

  const selected = methodologies.find((m) => m.id === selectedId) ?? methodologies[0] ?? null;

  const startCreate = () => {
    setEditing(true);
    setEditingId(null);
    setName("");
    setScope(defaultScope);
    setDescription("");
    setSystemHint("");
    setSteps([
      { title: "1. 核心问题", question: "" },
      { title: "2. 方法与机制", question: "" },
      { title: "3. 局限与启发", question: "" },
    ]);
    setError(null);
  };

  const startEdit = (m: MethodologyPublic) => {
    setEditing(true);
    setEditingId(m.id);
    setName(m.name);
    setScope(m.scope);
    setDescription(m.description);
    setSystemHint(m.system_hint);
    setSteps(m.steps.length > 0 ? m.steps.map((s) => ({ ...s })) : [{ title: "1. 步骤", question: "" }]);
    setError(null);
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const cleanedSteps = steps
        .map((s) => ({ title: s.title.trim(), question: s.question.trim() }))
        .filter((s) => s.title && s.question);
      if (!name.trim()) throw new Error("请填写方法论名称");
      if (cleanedSteps.length === 0) throw new Error("请至少填写 1 个完整的追问步骤");

      if (editingId) {
        return api.updateMethodology(editingId, {
          name: name.trim(),
          scope,
          description: description.trim(),
          system_hint: systemHint.trim(),
          steps: cleanedSteps,
        });
      }
      return api.createMethodology({
        name: name.trim(),
        scope,
        description: description.trim(),
        system_hint: systemHint.trim(),
        steps: cleanedSteps,
      });
    },
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: ["methodologies"] });
      setEditing(false);
      setEditingId(null);
      setSelectedId(saved.id);
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "保存失败");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteMethodology(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["methodologies"] });
      setSelectedId(methodologies[0]?.id ?? "");
    },
  });

  return (
    <div
      className="fixed inset-0 z-50 bg-black/35 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-3xl max-h-[85vh] bg-sheet border border-rule rounded-[10px] shadow-xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="px-5 py-3.5 border-b border-rule flex items-center justify-between bg-paper/50 shrink-0">
          <div>
            <h2 className="text-sm font-semibold text-ink">科研方法论库（Research Playbooks）</h2>
            <p className="text-xs text-ink-2 mt-0.5">
              按结构化追问框架分析论文，每条事实自动绑定原文坐标引用，未提及项显式标注。
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-[6px] text-ink-2 hover:text-ink hover:bg-paper"
            aria-label="关闭"
          >
            <X className="w-4 h-4" />
          </button>
        </header>

        <div className="flex-1 min-h-0 flex">
          {/* Left list */}
          <aside className="w-60 border-r border-rule bg-paper/40 p-3 overflow-y-auto shrink-0 space-y-2">
            <button
              type="button"
              onClick={startCreate}
              className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-[6px] border border-dashed border-accent/50 bg-accent-soft/60 text-accent text-xs font-medium hover:bg-accent-soft"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>新建自定义方法论</span>
            </button>

            <div className="space-y-1">
              {methodologies.map((m) => {
                const active = !editing && selected?.id === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => {
                      setEditing(false);
                      setSelectedId(m.id);
                    }}
                    className={`w-full text-left px-2.5 py-2 rounded-[6px] border text-xs transition-colors ${
                      active
                        ? "border-accent/40 bg-accent-soft text-accent font-medium"
                        : "border-transparent hover:bg-sheet text-ink"
                    }`}
                  >
                    <div className="truncate">{m.name}</div>
                    <div className="text-[11px] text-ink-2 mt-0.5 flex items-center gap-1.5">
                      <span>{m.is_builtin ? "内置" : "自定义"}</span>
                      <span>·</span>
                      <span>{m.steps.length} 步</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </aside>

          {/* Right detail or form */}
          <div className="flex-1 overflow-y-auto p-5">
            {editing ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-ink">
                    {editingId ? "编辑自定义方法论" : "新建自定义方法论"}
                  </h3>
                  <button
                    type="button"
                    onClick={() => setEditing(false)}
                    className="text-xs text-ink-2 hover:text-ink"
                  >
                    取消
                  </button>
                </div>

                {error && (
                  <div className="px-3 py-2 rounded-[6px] bg-unsupported/10 border border-unsupported/30 text-xs text-unsupported">
                    {error}
                  </div>
                )}

                <div className="grid grid-cols-3 gap-3">
                  <div className="col-span-2">
                    <label className="block text-xs text-ink-2 mb-1">方法论名称</label>
                    <input
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="例如：组会 3 分钟快讲法 / 深入一个技术模块"
                      className="w-full px-3 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-ink-2 mb-1">适用范围</label>
                    <select
                      value={scope}
                      onChange={(e) => setScope(e.target.value as "paper" | "multi" | "both")}
                      className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                    >
                      <option value="paper">单篇阅读</option>
                      <option value="multi">跨篇研究</option>
                      <option value="both">单篇与跨篇通用</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs text-ink-2 mb-1">适用场景说明（可选）</label>
                  <input
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="一句话说明这个方法论解决什么问题"
                    className="w-full px-3 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                  />
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-medium text-ink">追问步骤（按序逐条回答）</label>
                    <button
                      type="button"
                      onClick={() =>
                        setSteps((prev) => [
                          ...prev,
                          { title: `${prev.length + 1}. 新步骤`, question: "" },
                        ])
                      }
                      className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
                    >
                      <Plus className="w-3 h-3" />
                      <span>添加步骤</span>
                    </button>
                  </div>

                  {steps.map((st, idx) => (
                    <div
                      key={idx}
                      className="p-2.5 rounded-[6px] border border-rule bg-paper/30 space-y-1.5"
                    >
                      <div className="flex items-center gap-2">
                        <input
                          value={st.title}
                          onChange={(e) =>
                            setSteps((prev) =>
                              prev.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x))
                            )
                          }
                          placeholder={`步骤 ${idx + 1} 标题`}
                          className="flex-1 px-2.5 py-1 text-xs border border-rule rounded-[5px] bg-sheet font-medium"
                        />
                        {steps.length > 1 && (
                          <button
                            type="button"
                            onClick={() => setSteps((prev) => prev.filter((_, i) => i !== idx))}
                            className="p-1 text-ink-2 hover:text-unsupported"
                            title="移除步骤"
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
                            prev.map((x, i) => (i === idx ? { ...x, question: e.target.value } : x))
                          )
                        }
                        placeholder="具体追问内容，例如：旧方案具体痛在哪里？该方法依赖哪些隐含前提？"
                        className="w-full px-2.5 py-1 text-xs border border-rule rounded-[5px] bg-sheet resize-none"
                      />
                    </div>
                  ))}
                </div>

                <div>
                  <label className="block text-xs text-ink-2 mb-1">输出风格要求（可选）</label>
                  <input
                    value={systemHint}
                    onChange={(e) => setSystemHint(e.target.value)}
                    placeholder="例如：用大白话回答，最后用一张对比表总结"
                    className="w-full px-3 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                  />
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setEditing(false)}
                    className="px-3 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
                  >
                    取消
                  </button>
                  <button
                    type="button"
                    disabled={saveMutation.isPending}
                    onClick={() => saveMutation.mutate()}
                    className="px-4 py-1.5 rounded-[6px] bg-accent text-white text-xs font-medium disabled:opacity-40"
                  >
                    {saveMutation.isPending ? "保存中…" : "保存方法论"}
                  </button>
                </div>
              </div>
            ) : selected ? (
              <div className="space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-semibold text-ink">{selected.name}</h3>
                      <span className="px-2 py-0.5 rounded-[4px] text-[11px] bg-accent-soft text-accent">
                        {selected.is_builtin ? "内置科研框架" : "自定义"}
                      </span>
                    </div>
                    {selected.description && (
                      <p className="text-xs text-ink-2 mt-1 leading-relaxed">
                        {selected.description}
                      </p>
                    )}
                  </div>
                  {!selected.is_builtin && (
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => startEdit(selected)}
                        className="p-1.5 rounded-[6px] border border-rule text-ink-2 hover:text-ink"
                        title="编辑"
                      >
                        <Pencil className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteMutation.mutate(selected.id)}
                        className="p-1.5 rounded-[6px] border border-rule text-ink-2 hover:text-unsupported"
                        title="删除"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>

                <div className="space-y-2">
                  <div className="text-xs font-medium text-ink-2">框架追问清单</div>
                  <div className="space-y-1.5">
                    {selected.steps.map((st, idx) => (
                      <div
                        key={idx}
                        className="p-2.5 rounded-[6px] border border-rule bg-paper/40 text-xs"
                      >
                        <div className="font-medium text-ink">{st.title}</div>
                        <div className="text-ink-2 mt-0.5 leading-relaxed">{st.question}</div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="pt-2 border-t border-rule space-y-2">
                  <label className="block text-xs text-ink-2">
                    补充聚焦问题或概念（可选，留空则直接套用默认框架）
                  </label>
                  <div className="flex gap-2">
                    <input
                      value={customFocus}
                      onChange={(e) => setCustomFocus(e.target.value)}
                      placeholder="例如：重点拆解其中的伪瞬态分析（PTA）机制"
                      className="flex-1 px-3 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        const q = customFocus.trim()
                          ? `【${selected.name}】${customFocus.trim()}`
                          : undefined;
                        onRun(selected, q);
                        onClose();
                      }}
                      className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium shrink-0"
                    >
                      <Play className="w-3.5 h-3.5" />
                      <span>填入输入框</span>
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-ink-2">暂无方法论模板，点击左侧新建。</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
