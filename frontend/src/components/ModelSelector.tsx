import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Brain, Check, ChevronDown, Cpu, Settings } from "lucide-react";
import { api, type LLMProviderPublic, type ThinkingDepth } from "@/api/client";

export interface SelectedModelRef {
  providerId: string;
  model: string;
}

const STORAGE_KEY = "paperlens.selected_llm_model";
const CHANGE_EVENT = "paperlens:llm-model-changed";
const DEPTH_STORAGE_KEY = "paperlens.thinking_depth";
const DEPTH_CHANGE_EVENT = "paperlens:thinking-depth-changed";

const THINKING_OPTIONS: Array<{
  value: ThinkingDepth;
  label: string;
  shortLabel: string;
  hint: string;
}> = [
  { value: "off", label: "关闭思考", shortLabel: "关", hint: "直出回答，速度最快、耗费最少" },
  { value: "low", label: "浅度思考", shortLabel: "浅", hint: "轻度推理，兼顾速度与准确度" },
  { value: "medium", label: "中度思考", shortLabel: "中", hint: "适合常规推导与跨段落综合" },
  { value: "high", label: "深度思考", shortLabel: "深", hint: "适合复杂公式、审稿批判与跨篇分析" },
];

function readStoredSelection(): SelectedModelRef | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SelectedModelRef>;
    if (parsed.providerId && parsed.model) {
      return { providerId: parsed.providerId, model: parsed.model };
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

function readStoredDepth(): ThinkingDepth {
  try {
    const raw = window.localStorage.getItem(DEPTH_STORAGE_KEY);
    if (raw === "off" || raw === "low" || raw === "medium" || raw === "high") {
      return raw;
    }
  } catch {
    // ignore storage errors
  }
  return "off";
}

export function useSelectedLlmModel(): [
  SelectedModelRef | null,
  (next: SelectedModelRef | null) => void,
] {
  const [selected, setSelected] = useState<SelectedModelRef | null>(() => readStoredSelection());

  useEffect(() => {
    const onSync = () => setSelected(readStoredSelection());
    window.addEventListener(CHANGE_EVENT, onSync);
    return () => window.removeEventListener(CHANGE_EVENT, onSync);
  }, []);

  const update = (next: SelectedModelRef | null) => {
    setSelected(next);
    try {
      if (next) {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } else {
        window.localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // ignore storage errors
    }
    window.dispatchEvent(new Event(CHANGE_EVENT));
  };

  return [selected, update];
}

export function useThinkingDepth(): [ThinkingDepth, (next: ThinkingDepth) => void] {
  const [depth, setDepth] = useState<ThinkingDepth>(() => readStoredDepth());

  useEffect(() => {
    const onSync = () => setDepth(readStoredDepth());
    window.addEventListener(DEPTH_CHANGE_EVENT, onSync);
    return () => window.removeEventListener(DEPTH_CHANGE_EVENT, onSync);
  }, []);

  const update = (next: ThinkingDepth) => {
    setDepth(next);
    try {
      window.localStorage.setItem(DEPTH_STORAGE_KEY, next);
    } catch {
      // ignore storage errors
    }
    window.dispatchEvent(new Event(DEPTH_CHANGE_EVENT));
  };

  return [depth, update];
}

interface Props {
  value: SelectedModelRef | null;
  onChange: (next: SelectedModelRef | null) => void;
  disabled?: boolean;
  placement?: "top" | "bottom";
  compact?: boolean;
}

export function ModelSelector({
  value,
  onChange,
  disabled = false,
  placement = "top",
  compact = false,
}: Props) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  const { data: providers = [] } = useQuery({
    queryKey: ["llm-providers"],
    queryFn: api.listLlmProviders,
    staleTime: 30_000,
  });

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  const resolveActive = (): { provider: LLMProviderPublic | null; model: string } => {
    if (value) {
      const matched = providers.find((p) => p.id === value.providerId);
      if (matched && matched.models.includes(value.model)) {
        return { provider: matched, model: value.model };
      }
    }
    const def = providers.find((p) => p.is_default) ?? providers[0] ?? null;
    return { provider: def, model: def?.default_model || def?.models[0] || "默认模型" };
  };

  const active = resolveActive();

  return (
    <div ref={rootRef} className="relative inline-block">
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        title={
          active.provider
            ? `当前模型：${active.provider.name} / ${active.model}（点击切换）`
            : "点击选择模型供应商"
        }
        className={`inline-flex items-center gap-1.5 rounded-md border border-rule bg-sheet hover:border-accent/50 hover:text-accent text-ink whitespace-nowrap shrink-0 transition-colors disabled:opacity-40 ${
          compact ? "px-2 py-1 text-[11px] max-w-[148px]" : "px-2.5 py-1 text-xs max-w-[188px]"
        }`}
      >
        <span
          className={`w-1.5 h-1.5 rounded-full shrink-0 ${
            active.provider && !active.provider.has_api_key && active.provider.provider_type !== "ollama"
              ? "bg-amber-500"
              : "bg-accent"
          }`}
        />
        <Cpu className={compact ? "w-3 h-3 shrink-0 text-ink-2" : "w-3.5 h-3.5 shrink-0 text-ink-2"} />
        <span className="truncate font-mono font-medium">{active.model}</span>
        {active.provider &&
          !active.provider.has_api_key &&
          active.provider.provider_type !== "ollama" && (
            <span className="text-[10px] font-medium text-amber-700 shrink-0">未配Key</span>
          )}
        <ChevronDown className="w-3 h-3 shrink-0 opacity-60" />
      </button>

      {open && (
        <div
          className={`absolute z-30 w-64 rounded-[8px] border border-rule bg-sheet shadow-lg py-1.5 text-xs ${
            placement === "top" ? "bottom-full mb-1.5 left-0" : "top-full mt-1.5 right-0"
          }`}
        >
          <div className="px-3 py-1 flex items-center justify-between border-b border-rule/70">
            <span className="text-[11px] font-medium text-ink-2">选择回答模型</span>
            <Link
              to="/settings"
              onClick={() => setOpen(false)}
              className="inline-flex items-center gap-1 text-[11px] text-accent hover:underline"
            >
              <Settings className="w-3 h-3" />
              <span>管理供应商</span>
            </Link>
          </div>

          <div className="max-h-64 overflow-y-auto py-1">
            {providers.length === 0 ? (
              <div className="px-3 py-3 text-center text-ink-2 space-y-1.5">
                <p>暂未配置模型供应商</p>
                <Link
                  to="/settings"
                  onClick={() => setOpen(false)}
                  className="inline-block text-accent underline"
                >
                  前往系统设置添加
                </Link>
              </div>
            ) : (
              providers.map((p) => (
                <div key={p.id} className="py-1">
                  <div className="px-3 py-0.5 flex items-center justify-between text-[11px] text-ink-2">
                    <span className="font-medium truncate">{p.name}</span>
                    {p.is_default && (
                      <span className="px-1.5 py-0.2 rounded bg-accent-soft text-accent text-[10px] shrink-0">
                        默认
                      </span>
                    )}
                  </div>
                  {p.models.map((m) => {
                    const isSelected = active.provider?.id === p.id && active.model === m;
                    return (
                      <button
                        key={`${p.id}:${m}`}
                        type="button"
                        onClick={() => {
                          onChange({ providerId: p.id, model: m });
                          setOpen(false);
                        }}
                        className={`w-full px-3 py-1.5 text-left flex items-center justify-between gap-2 hover:bg-paper transition-colors ${
                          isSelected ? "bg-accent-soft/80 text-accent font-medium" : "text-ink"
                        }`}
                      >
                        <span className="truncate font-mono text-[11px]">{m}</span>
                        {isSelected && <Check className="w-3.5 h-3.5 shrink-0 text-accent" />}
                      </button>
                    );
                  })}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

interface DepthProps {
  value: ThinkingDepth;
  onChange: (next: ThinkingDepth) => void;
  disabled?: boolean;
  placement?: "top" | "bottom";
  compact?: boolean;
}

export function ThinkingDepthSelector({
  value,
  onChange,
  disabled = false,
  placement = "top",
  compact = false,
}: DepthProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  const current = THINKING_OPTIONS.find((o) => o.value === value) ?? THINKING_OPTIONS[0];
  const isActive = value !== "off";

  return (
    <div ref={rootRef} className="relative inline-block">
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        title={`思考深度：${current.label}（${current.hint}）`}
        className={`inline-flex items-center gap-1 rounded-md border whitespace-nowrap shrink-0 transition-colors disabled:opacity-40 ${
          isActive
            ? "border-accent/40 bg-accent-soft text-accent font-medium"
            : "border-rule bg-sheet text-ink-2 hover:border-accent/50 hover:text-accent"
        } ${compact ? "px-2 py-1 text-[11px]" : "px-2.5 py-1 text-xs"}`}
      >
        <Brain className={compact ? "w-3 h-3 shrink-0" : "w-3.5 h-3.5 shrink-0"} />
        <span>思考·{current.shortLabel}</span>
        <ChevronDown className="w-3 h-3 shrink-0 opacity-60" />
      </button>

      {open && (
        <div
          className={`absolute z-30 w-56 rounded-[8px] border border-rule bg-sheet shadow-lg py-1.5 text-xs ${
            placement === "top" ? "bottom-full mb-1.5 left-0" : "top-full mt-1.5 right-0"
          }`}
        >
          <div className="px-3 py-1 border-b border-rule/70 text-[11px] font-medium text-ink-2">
            选择思考深度（LiteLLM 自动适配）
          </div>
          <div className="py-1">
            {THINKING_OPTIONS.map((opt) => {
              const selected = opt.value === value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                  }}
                  className={`w-full px-3 py-1.5 text-left flex items-start justify-between gap-2 hover:bg-paper transition-colors ${
                    selected ? "bg-accent-soft/80 text-accent" : "text-ink"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="font-medium text-xs">{opt.label}</div>
                    <div className="text-[10px] text-ink-2 mt-0.5">{opt.hint}</div>
                  </div>
                  {selected && <Check className="w-3.5 h-3.5 shrink-0 mt-0.5 text-accent" />}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
