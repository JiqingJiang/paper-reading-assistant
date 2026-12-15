import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  CheckCircle2,
  Cpu,
  Loader2,
  Pencil,
  PlugZap,
  Plus,
  RefreshCw,
  Star,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import {
  api,
  apiRequest,
  type LLMProviderPublic,
  type LLMProviderTestResponse,
} from "@/api/client";
import { useAuthStore } from "@/stores/authStore";

interface ProviderPreset {
  type: string;
  label: string;
  baseUrl: string;
  models: string[];
  disableThinking?: boolean;
  keyHint: string;
}

const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    type: "deepseek",
    label: "DeepSeek",
    baseUrl: "https://api.deepseek.com/v1",
    models: ["deepseek-chat", "deepseek-reasoner"],
    keyHint: "sk-...",
  },
  {
    type: "zhipu",
    label: "智谱 GLM",
    baseUrl: "https://open.bigmodel.cn/api/paas/v4",
    models: ["glm-4.5-air", "glm-4.5", "glm-4-plus"],
    disableThinking: true,
    keyHint: "智谱 API Key",
  },
  {
    type: "openai",
    label: "OpenAI",
    baseUrl: "https://api.openai.com/v1",
    models: ["gpt-4o-mini", "gpt-4o", "o3-mini", "o4-mini"],
    keyHint: "sk-...",
  },
  {
    type: "anthropic",
    label: "Anthropic Claude",
    baseUrl: "https://api.anthropic.com",
    models: ["claude-3-7-sonnet-20250219", "claude-3-5-sonnet-20241022"],
    keyHint: "sk-ant-...",
  },
  {
    type: "gemini",
    label: "Google Gemini",
    baseUrl: "https://generativelanguage.googleapis.com",
    models: ["gemini-2.5-pro", "gemini-2.5-flash"],
    keyHint: "AIza...",
  },
  {
    type: "dashscope",
    label: "通义千问 DashScope",
    baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    models: ["qwen-plus", "qwen-max", "qwen-turbo"],
    keyHint: "sk-...",
  },
  {
    type: "moonshot",
    label: "Moonshot Kimi",
    baseUrl: "https://api.moonshot.cn/v1",
    models: ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
    keyHint: "sk-...",
  },
  {
    type: "openrouter",
    label: "OpenRouter",
    baseUrl: "https://openrouter.ai/api/v1",
    models: ["anthropic/claude-3.7-sonnet", "google/gemini-2.5-pro", "openai/gpt-4o"],
    keyHint: "sk-or-...",
  },
  {
    type: "ollama",
    label: "本地 Ollama",
    baseUrl: "http://localhost:11434/v1",
    models: ["qwen2.5:14b", "deepseek-r1:8b", "llama3.1:8b"],
    keyHint: "本地 Ollama 可留空",
  },
  {
    type: "openai_compatible",
    label: "自定义 OpenAI 兼容",
    baseUrl: "https://",
    models: ["custom-model"],
    keyHint: "sk-...",
  },
];

interface FormState {
  id: string | null;
  name: string;
  providerType: string;
  baseUrl: string;
  apiKey: string;
  modelsText: string;
  defaultModel: string;
  disableThinking: boolean;
  isDefault: boolean;
}

function emptyForm(preset: ProviderPreset = PROVIDER_PRESETS[0]): FormState {
  return {
    id: null,
    name: preset.label,
    providerType: preset.type,
    baseUrl: preset.baseUrl,
    apiKey: "",
    modelsText: preset.models.join(", "),
    defaultModel: preset.models[0] ?? "",
    disableThinking: Boolean(preset.disableThinking),
    isDefault: false,
  };
}

function parseModels(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of text.split(/[\n,，]+/)) {
    const m = part.trim();
    if (m && !seen.has(m)) {
      seen.add(m);
      out.push(m);
    }
  }
  return out;
}

export function SettingsPage() {
  const user = useAuthStore((s) => s.user);
  const qc = useQueryClient();
  const isAdmin = user?.role === "admin";

  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<FormState>(() => emptyForm());
  const [formError, setFormError] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, LLMProviderTestResponse>>({});
  const [testingId, setTestingId] = useState<string | null>(null);
  const [discoveredModels, setDiscoveredModels] = useState<string[]>([]);
  const [discovering, setDiscovering] = useState(false);
  const [discoverStatus, setDiscoverStatus] = useState<{ ok: boolean; message: string } | null>(
    null
  );
  const [modelSearch, setModelSearch] = useState("");
  const lastAutoDiscoverKeyRef = useRef<string>("");

  const { data: providers = [], isLoading: loadingProviders } = useQuery({
    queryKey: ["llm-providers"],
    queryFn: api.listLlmProviders,
  });

  const { data: invites = [] } = useQuery({
    queryKey: ["admin-invites"],
    queryFn: () => apiRequest<Array<{ code: string; used_by: string | null }>>("/admin/invites"),
    enabled: isAdmin,
  });

  const createInvite = useMutation({
    mutationFn: () =>
      apiRequest("/admin/invites", {
        method: "POST",
        body: JSON.stringify({ expires_in_days: 7 }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-invites"] }),
  });

  const saveProvider = useMutation({
    mutationFn: async () => {
      const models = parseModels(form.modelsText);
      if (!form.name.trim()) throw new Error("请填写供应商名称");
      if (!form.baseUrl.trim()) throw new Error("请填写 Base URL");
      if (models.length === 0) throw new Error("请至少填写一个模型名称");
      const defaultModel =
        form.defaultModel.trim() && models.includes(form.defaultModel.trim())
          ? form.defaultModel.trim()
          : models[0];

      if (form.id) {
        return api.updateLlmProvider(form.id, {
          name: form.name.trim(),
          provider_type: form.providerType,
          base_url: form.baseUrl.trim(),
          ...(form.apiKey.trim() ? { api_key: form.apiKey.trim() } : {}),
          models,
          default_model: defaultModel,
          disable_thinking: form.disableThinking,
          is_default: form.isDefault,
        });
      }
      return api.createLlmProvider({
        name: form.name.trim(),
        provider_type: form.providerType,
        base_url: form.baseUrl.trim(),
        api_key: form.apiKey.trim(),
        models,
        default_model: defaultModel,
        disable_thinking: form.disableThinking,
        is_default: form.isDefault,
      });
    },
    onSuccess: () => {
      setFormError(null);
      setShowForm(false);
      qc.invalidateQueries({ queryKey: ["llm-providers"] });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "保存失败，请检查配置。");
    },
  });

  const setDefaultMut = useMutation({
    mutationFn: (providerId: string) => api.setDefaultLlmProvider(providerId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["llm-providers"] }),
  });

  const deleteMut = useMutation({
    mutationFn: (providerId: string) => api.deleteLlmProvider(providerId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["llm-providers"] }),
  });

  const handleTest = async (p: LLMProviderPublic) => {
    setTestingId(p.id);
    try {
      const res = await api.testLlmProvider(p.id, p.default_model);
      setTestResults((prev) => ({ ...prev, [p.id]: res }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [p.id]: {
          ok: false,
          message: err instanceof Error ? err.message : "测试请求失败",
        },
      }));
    } finally {
      setTestingId(null);
    }
  };

  const runDiscoverModels = useCallback(
    async (target: {
      providerType: string;
      baseUrl: string;
      apiKey: string;
      providerId: string | null;
      autoApply: boolean;
    }) => {
      setDiscovering(true);
      setDiscoverStatus(null);
      try {
        const res = await api.discoverLlmModels({
          provider_type: target.providerType,
          base_url: target.baseUrl,
          api_key: target.apiKey,
          provider_id: target.providerId,
        });
        setDiscoverStatus({ ok: res.ok, message: res.message });
        if (res.ok && res.models.length > 0) {
          setDiscoveredModels(res.models);
          if (target.autoApply) {
            const autoSelected = res.models.length <= 12 ? res.models : res.models.slice(0, 8);
            setForm((prev) => {
              const nextDefault = autoSelected.includes(prev.defaultModel)
                ? prev.defaultModel
                : (autoSelected[0] ?? "");
              return {
                ...prev,
                modelsText: autoSelected.join(", "),
                defaultModel: nextDefault,
              };
            });
          }
        }
      } catch (err) {
        setDiscoverStatus({
          ok: false,
          message: err instanceof Error ? err.message : "自动获取模型列表失败",
        });
      } finally {
        setDiscovering(false);
      }
    },
    []
  );

  // Auto-fetch available models shortly after entering a valid Base URL + API Key
  useEffect(() => {
    if (!showForm) return;
    const url = form.baseUrl.trim();
    const key = form.apiKey.trim();
    if (!/^https?:\/\/.+/i.test(url) || key.length < 8) return;
    const signature = `${form.providerType}|${url}|${key}`;
    if (lastAutoDiscoverKeyRef.current === signature) return;
    const timer = window.setTimeout(() => {
      lastAutoDiscoverKeyRef.current = signature;
      runDiscoverModels({
        providerType: form.providerType,
        baseUrl: url,
        apiKey: key,
        providerId: form.id,
        autoApply: !form.id,
      });
    }, 650);
    return () => window.clearTimeout(timer);
  }, [showForm, form.providerType, form.baseUrl, form.apiKey, form.id, runDiscoverModels]);

  const openCreateForm = (preset: ProviderPreset = PROVIDER_PRESETS[0]) => {
    setForm(emptyForm(preset));
    setFormError(null);
    setDiscoveredModels([]);
    setDiscoverStatus(null);
    setModelSearch("");
    lastAutoDiscoverKeyRef.current = "";
    setShowForm(true);
  };

  const openEditForm = (p: LLMProviderPublic) => {
    setForm({
      id: p.id,
      name: p.name,
      providerType: p.provider_type,
      baseUrl: p.base_url,
      apiKey: "",
      modelsText: p.models.join(", "),
      defaultModel: p.default_model,
      disableThinking: p.disable_thinking,
      isDefault: p.is_default,
    });
    setFormError(null);
    setDiscoveredModels([]);
    setDiscoverStatus(null);
    setModelSearch("");
    lastAutoDiscoverKeyRef.current = "";
    setShowForm(true);
  };

  const parsedFormModels = parseModels(form.modelsText);
  const activePreset = PROVIDER_PRESETS.find((x) => x.type === form.providerType);

  const toggleDiscoveredModel = (modelId: string) => {
    setForm((prev) => {
      const current = parseModels(prev.modelsText);
      const exists = current.includes(modelId);
      const next = exists ? current.filter((m) => m !== modelId) : [...current, modelId];
      const nextDefault = next.includes(prev.defaultModel) ? prev.defaultModel : (next[0] ?? "");
      return { ...prev, modelsText: next.join(", "), defaultModel: nextDefault };
    });
  };

  const filteredDiscovered = modelSearch.trim()
    ? discoveredModels.filter((m) => m.toLowerCase().includes(modelSearch.trim().toLowerCase()))
    : discoveredModels;

  return (
    <div className="p-8 max-w-4xl mx-auto space-y-6">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-[20px] font-semibold text-ink">系统设置</h1>
          <p className="text-xs text-ink-2 mt-1">
            当前账号：{user?.display_name}（{user?.email} · {isAdmin ? "管理员" : "研究者"}）
          </p>
        </div>
        <button
          type="button"
          onClick={() => openCreateForm()}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium shrink-0"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>新增模型供应商</span>
        </button>
      </header>

      <div className="p-4 rounded-[8px] border border-rule bg-sheet text-xs text-ink-2">
        模型接入说明：底层已接入 <strong>LiteLLM</strong>，原生支持 OpenAI、Anthropic Claude、Google Gemini、DeepSeek、智谱 GLM、通义千问、Kimi、OpenRouter 与本地 Ollama，并在对话中支持按次切换模型与「思考深度（关 / 浅 / 中 / 深）」。API Key 仅保存在后端，接口与界面均脱敏展示。
      </div>

      {/* Add / Edit Provider Form */}
      {showForm && (
        <section className="p-5 rounded-[8px] border border-accent/40 bg-sheet space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">
              {form.id ? "编辑模型供应商" : "新增模型供应商"}
            </h2>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="p-1 text-ink-2 hover:text-ink"
              title="关闭表单"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {!form.id && (
            <div className="space-y-1.5">
              <div className="text-[11px] text-ink-2">快速选择常见供应商模板：</div>
              <div className="flex flex-wrap gap-1.5">
                {PROVIDER_PRESETS.map((preset) => (
                  <button
                    key={preset.type}
                    type="button"
                    onClick={() =>
                      setForm((prev) => ({
                        ...prev,
                        name: preset.label,
                        providerType: preset.type,
                        baseUrl: preset.baseUrl,
                        modelsText: preset.models.join(", "),
                        defaultModel: preset.models[0] ?? "",
                        disableThinking: Boolean(preset.disableThinking),
                      }))
                    }
                    className={`px-2.5 py-1 rounded-[6px] border text-xs transition-colors ${
                      form.providerType === preset.type
                        ? "border-accent bg-accent-soft text-accent font-medium"
                        : "border-rule bg-paper/60 text-ink-2 hover:text-ink"
                    }`}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <label className="space-y-1">
              <span className="text-ink-2">供应商名称</span>
              <input
                value={form.name}
                onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                placeholder="例如：DeepSeek 官方"
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink"
              />
            </label>
            <label className="space-y-1">
              <span className="text-ink-2">Base URL（OpenAI 兼容接口地址）</span>
              <input
                value={form.baseUrl}
                onChange={(e) => setForm((f) => ({ ...f, baseUrl: e.target.value }))}
                placeholder="https://api.deepseek.com/v1"
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink font-mono"
              />
            </label>
            <div className="space-y-1 md:col-span-2">
              <span className="text-ink-2">
                API Key{form.id ? "（留空则保持已保存的 Key 不变）" : "（填入后将自动获取可用模型列表）"}
              </span>
              <div className="flex items-center gap-2">
                <input
                  type="password"
                  value={form.apiKey}
                  onChange={(e) => setForm((f) => ({ ...f, apiKey: e.target.value }))}
                  placeholder={activePreset?.keyHint || "sk-..."}
                  className="flex-1 px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink font-mono"
                />
                <button
                  type="button"
                  disabled={discovering || !/^https?:\/\/.+/i.test(form.baseUrl.trim())}
                  onClick={() =>
                    runDiscoverModels({
                      providerType: form.providerType,
                      baseUrl: form.baseUrl.trim(),
                      apiKey: form.apiKey.trim(),
                      providerId: form.id,
                      autoApply: true,
                    })
                  }
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] border border-accent/40 bg-accent-soft text-accent hover:bg-accent-soft-hover text-xs font-medium whitespace-nowrap shrink-0 disabled:opacity-40"
                  title="调用供应商 /models 接口自动拉取当前 API Key 可用的模型列表"
                >
                  {discovering ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                  ) : (
                    <RefreshCw className="w-3.5 h-3.5 shrink-0" />
                  )}
                  <span>{discovering ? "获取中…" : "获取模型列表"}</span>
                </button>
              </div>
              {discoverStatus && (
                <p
                  className={`text-[11px] ${
                    discoverStatus.ok ? "text-accent" : "text-ink-2"
                  }`}
                >
                  {discoverStatus.message}
                </p>
              )}
            </div>

            {discoveredModels.length > 0 && (
              <div className="md:col-span-2 p-3 rounded-[8px] border border-rule bg-paper/40 space-y-2">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-[11px] font-medium text-ink">
                    已拉取到 {discoveredModels.length} 个模型（勾选需要启用的模型，当前已选 {parsedFormModels.length} 个）
                  </span>
                  <div className="flex items-center gap-1.5">
                    <input
                      value={modelSearch}
                      onChange={(e) => setModelSearch(e.target.value)}
                      placeholder="筛选模型…"
                      className="px-2 py-0.5 text-[11px] border border-rule rounded-[5px] bg-sheet text-ink w-36"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setForm((prev) => ({
                          ...prev,
                          modelsText: filteredDiscovered.join(", "),
                          defaultModel: filteredDiscovered[0] ?? prev.defaultModel,
                        }))
                      }
                      className="px-2 py-0.5 rounded-[5px] border border-rule bg-sheet text-[11px] text-ink-2 hover:text-accent whitespace-nowrap"
                    >
                      全选
                    </button>
                    <button
                      type="button"
                      onClick={() => setForm((prev) => ({ ...prev, modelsText: "", defaultModel: "" }))}
                      className="px-2 py-0.5 rounded-[5px] border border-rule bg-sheet text-[11px] text-ink-2 hover:text-ink whitespace-nowrap"
                    >
                      清空
                    </button>
                  </div>
                </div>
                <div className="max-h-40 overflow-y-auto flex flex-wrap gap-1.5 pt-0.5">
                  {filteredDiscovered.map((m) => {
                    const selected = parsedFormModels.includes(m);
                    return (
                      <button
                        key={m}
                        type="button"
                        onClick={() => toggleDiscoveredModel(m)}
                        className={`inline-flex items-center gap-1 px-2 py-1 rounded-[5px] border font-mono text-[11px] transition-colors ${
                          selected
                            ? "border-accent bg-accent-soft text-accent font-medium"
                            : "border-rule bg-sheet text-ink-2 hover:text-ink hover:border-slate-300"
                        }`}
                      >
                        {selected && <Check className="w-3 h-3 shrink-0" />}
                        <span>{m}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <label className="space-y-1 md:col-span-2">
              <span className="text-ink-2">
                已启用模型列表（自动勾选同步于此，也可手动增删，逗号或换行分隔）
              </span>
              <textarea
                rows={2}
                value={form.modelsText}
                onChange={(e) => setForm((f) => ({ ...f, modelsText: e.target.value }))}
                placeholder="deepseek-chat, deepseek-reasoner"
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink font-mono resize-none"
              />
            </label>
            <label className="space-y-1">
              <span className="text-ink-2">该供应商默认模型</span>
              <select
                value={
                  parsedFormModels.includes(form.defaultModel)
                    ? form.defaultModel
                    : (parsedFormModels[0] ?? "")
                }
                onChange={(e) => setForm((f) => ({ ...f, defaultModel: e.target.value }))}
                className="w-full px-3 py-1.5 border border-rule rounded-[6px] bg-paper/40 text-ink font-mono"
              >
                {parsedFormModels.length === 0 ? (
                  <option value="">请先填写模型列表</option>
                ) : (
                  parsedFormModels.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))
                )}
              </select>
            </label>
            <div className="flex flex-col justify-end gap-2 pb-1">
              <label className="inline-flex items-center gap-2 text-ink cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.isDefault}
                  onChange={(e) => setForm((f) => ({ ...f, isDefault: e.target.checked }))}
                  className="accent-accent"
                />
                <span>设为我的默认供应商</span>
              </label>
              <label className="inline-flex items-center gap-2 text-ink-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.disableThinking}
                  onChange={(e) => setForm((f) => ({ ...f, disableThinking: e.target.checked }))}
                  className="accent-accent"
                />
                <span>关闭深度思考参数（适用于智谱 GLM-4.5 等接口）</span>
              </label>
            </div>
          </div>

          {formError && <p className="text-xs text-unsupported">{formError}</p>}

          <div className="flex items-center gap-2 pt-1">
            <button
              type="button"
              disabled={saveProvider.isPending}
              onClick={() => saveProvider.mutate()}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-[6px] bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-40"
            >
              <Check className="w-3.5 h-3.5" />
              <span>{saveProvider.isPending ? "保存中…" : "保存供应商"}</span>
            </button>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="px-3.5 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:bg-paper"
            >
              取消
            </button>
          </div>
        </section>
      )}

      {/* Configured Providers List */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-ink">已配置的模型供应商（{providers.length}）</h2>
            <p className="text-xs text-ink-2 mt-0.5">
              可同时配置多家供应商；在单篇阅读器或跨篇对话窗口底部可随时切换任意供应商与模型回答。
            </p>
          </div>
        </div>

        {loadingProviders ? (
          <div className="p-6 text-center text-xs text-ink-2 border border-rule rounded-[8px] bg-sheet">
            正在加载供应商列表…
          </div>
        ) : providers.length === 0 ? (
          <div className="p-8 text-center space-y-2 border border-dashed border-rule rounded-[8px] bg-sheet">
            <p className="text-sm text-ink">尚未配置模型供应商</p>
            <p className="text-xs text-ink-2">点击右上角「新增模型供应商」，支持 DeepSeek、智谱 GLM、OpenAI、通义千问、Kimi、OpenRouter 与本地 Ollama。</p>
          </div>
        ) : (
          <div className="space-y-3">
            {providers.map((p) => {
              const testRes = testResults[p.id];
              const isTesting = testingId === p.id;
              return (
                <div
                  key={p.id}
                  className={`p-4 rounded-[8px] border bg-sheet space-y-2.5 transition-colors ${
                    p.is_default ? "border-accent/50" : "border-rule"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3 flex-wrap">
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <Cpu className="w-4 h-4 text-accent shrink-0" />
                        <span className="text-sm font-semibold text-ink">{p.name}</span>
                        {p.is_default && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] bg-accent-soft text-accent text-[11px] font-medium">
                            <Star className="w-3 h-3 fill-current" />
                            默认
                          </span>
                        )}
                        {p.is_system_env && (
                          <span className="px-2 py-0.5 rounded-[4px] bg-paper border border-rule text-[11px] text-ink-2">
                            环境变量只读
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-ink-2 font-mono break-all">
                        {p.base_url} · Key:{" "}
                        {p.has_api_key
                          ? p.api_key_masked
                          : p.provider_type === "ollama"
                            ? "本地免 Key"
                            : "未配置"}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 text-xs shrink-0">
                      <button
                        type="button"
                        disabled={isTesting}
                        onClick={() => handleTest(p)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[6px] border border-rule bg-paper/60 text-ink-2 hover:text-accent hover:border-accent/40 disabled:opacity-40"
                      >
                        <PlugZap className="w-3.5 h-3.5" />
                        <span>{isTesting ? "测试中…" : "测试连通"}</span>
                      </button>
                      {!p.is_default && (
                        <button
                          type="button"
                          onClick={() => setDefaultMut.mutate(p.id)}
                          className="px-2.5 py-1 rounded-[6px] border border-rule bg-paper/60 text-ink-2 hover:text-accent hover:border-accent/40"
                        >
                          设为默认
                        </button>
                      )}
                      {!p.is_system_env && (
                        <>
                          <button
                            type="button"
                            onClick={() => openEditForm(p)}
                            title="编辑供应商"
                            className="p-1.5 rounded-[6px] border border-rule bg-paper/60 text-ink-2 hover:text-ink"
                          >
                            <Pencil className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => deleteMut.mutate(p.id)}
                            title="删除供应商"
                            className="p-1.5 rounded-[6px] border border-rule bg-paper/60 text-ink-2 hover:text-unsupported"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {p.models.map((m) => (
                      <span
                        key={m}
                        className={`px-2 py-0.5 rounded-[4px] font-mono text-[11px] border ${
                          m === p.default_model
                            ? "border-accent/40 bg-accent-soft/70 text-accent font-medium"
                            : "border-rule bg-paper/50 text-ink-2"
                        }`}
                      >
                        {m}
                        {m === p.default_model ? " (默认)" : ""}
                      </span>
                    ))}
                  </div>

                  {testRes && (
                    <div
                      className={`flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-[6px] border ${
                        testRes.ok
                          ? "border-accent/30 bg-accent-soft/60 text-accent"
                          : "border-unsupported/30 bg-unsupported/5 text-unsupported"
                      }`}
                    >
                      {testRes.ok ? (
                        <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                      ) : (
                        <XCircle className="w-3.5 h-3.5 shrink-0" />
                      )}
                      <span className="truncate">{testRes.message}</span>
                      {typeof testRes.latency_ms === "number" && (
                        <span className="ml-auto font-mono text-[11px] shrink-0">
                          {testRes.latency_ms}ms
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {isAdmin && (
        <section className="p-5 rounded-[8px] border border-rule bg-sheet space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">邀请码管理（管理员）</h2>
            <button
              type="button"
              onClick={() => createInvite.mutate()}
              className="px-3 py-1.5 rounded-[6px] border border-rule text-xs hover:bg-paper"
            >
              生成新邀请码
            </button>
          </div>
          <div className="space-y-1.5 text-xs">
            {invites.length === 0 ? (
              <p className="text-ink-2">暂无邀请码。</p>
            ) : (
              invites.map((inv) => (
                <div
                  key={inv.code}
                  className="flex items-center justify-between px-3 py-2 rounded-[6px] bg-paper border border-rule font-mono"
                >
                  <span>{inv.code}</span>
                  <span className="text-ink-2">{inv.used_by ? "已使用" : "可用"}</span>
                </div>
              ))
            )}
          </div>
        </section>
      )}
    </div>
  );
}
