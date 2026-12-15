import { useState } from "react";
import { Pin, Plus, RefreshCw, Sparkles, Trash2, X } from "lucide-react";
import { api, type ChatSessionPublic } from "@/api/client";

interface Props {
  session: ChatSessionPublic;
  onUpdated: (updated: ChatSessionPublic) => void;
  onClose: () => void;
}

export function SessionMemoryModal({ session, onUpdated, onClose }: Props) {
  const rawSettings = (session.settings ?? {}) as Record<string, unknown>;
  const [summary, setSummary] = useState<string>(String(rawSettings.rolling_summary ?? ""));
  const [pinned, setPinned] = useState<string[]>(
    Array.isArray(rawSettings.pinned_notes)
      ? rawSettings.pinned_notes.map((x) => String(x)).filter(Boolean)
      : []
  );
  const [dismissedPins, setDismissedPins] = useState<string[]>(
    Array.isArray(rawSettings.dismissed_pins)
      ? rawSettings.dismissed_pins.map((x) => String(x)).filter(Boolean)
      : []
  );
  const [newPin, setNewPin] = useState("");
  const [saving, setSaving] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const addPin = () => {
    const t = newPin.trim();
    if (!t) return;
    setPinned((prev) => [...prev, t]);
    setNewPin("");
  };

  const updatePinAt = (idx: number, val: string) => {
    setPinned((prev) => prev.map((item, i) => (i === idx ? val : item)));
  };

  const removePinAt = (idx: number) => {
    const removed = pinned[idx]?.trim();
    setPinned((prev) => prev.filter((_, i) => i !== idx));
    if (removed) {
      setDismissedPins((prev) => (prev.includes(removed) ? prev : [...prev, removed]));
    }
  };

  const handleAutoRefresh = async () => {
    setRefreshing(true);
    setNotice(null);
    try {
      const updated = await api.refreshSessionMemory(session.id);
      const nextRaw = (updated.settings ?? {}) as Record<string, unknown>;
      setSummary(String(nextRaw.rolling_summary ?? ""));
      setPinned(
        Array.isArray(nextRaw.pinned_notes)
          ? nextRaw.pinned_notes.map((x) => String(x)).filter(Boolean)
          : []
      );
      setDismissedPins(
        Array.isArray(nextRaw.dismissed_pins)
          ? nextRaw.dismissed_pins.map((x) => String(x)).filter(Boolean)
          : []
      );
      onUpdated(updated);
      setNotice("已根据当前对话自动提炼并填充最新记忆，你可以直接修改或保存。");
    } catch {
      setNotice("提炼失败，请确认对话已有内容且服务正常。");
    } finally {
      setRefreshing(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const cleanedPins = pinned.map((x) => x.trim()).filter(Boolean);
      const nextSettings: Record<string, unknown> = {
        ...rawSettings,
        rolling_summary: summary.trim(),
        pinned_notes: cleanedPins,
        dismissed_pins: dismissedPins,
      };
      const updated = await api.updateChatSession(session.id, { settings: nextSettings });
      onUpdated(updated);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/35 backdrop-blur-[1px] flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl bg-sheet border border-rule rounded-2xl shadow-elevated overflow-hidden flex flex-col max-h-[85vh]"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="px-5 py-4 border-b border-rule/80 bg-paper/60 flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-ink">会话记忆与防截断设置</h2>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-accent-soft text-accent text-[11px] font-medium">
                <Sparkles className="w-3 h-3" />
                <span>自动维护 · 可修改</span>
              </span>
            </div>
            <p className="text-xs text-ink-2 mt-1 leading-relaxed">
              系统会在每轮对话后自动提炼研究摘要与关键约束，防止长对话遗忘；你无需手动从零填写，随时可直接编辑或增删。
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-ink-2 hover:text-ink hover:bg-paper transition-colors shrink-0"
            aria-label="关闭"
          >
            <X className="w-4 h-4" />
          </button>
        </header>

        <div className="p-5 overflow-y-auto space-y-5">
          <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-paper border border-rule/80">
            <span className="text-xs text-ink-2">
              {notice || "对话过程中会自动写入记忆；也可手动触发 AI 重新整理当前会话。"}
            </span>
            <button
              type="button"
              disabled={refreshing}
              onClick={handleAutoRefresh}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-accent/30 bg-accent-soft text-accent hover:bg-accent-soft-hover text-xs font-medium shrink-0 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              <span>{refreshing ? "提炼中…" : "AI 重新提炼"}</span>
            </button>
          </div>

          {/* Auto-extracted & editable pinned notes */}
          <div className="space-y-2">
            <label className="flex items-center gap-1.5 text-xs font-medium text-ink">
              <Pin className="w-3.5 h-3.5 text-accent" />
              <span>持久约束与关键结论（自动提炼并置顶，点击条目即可直接修改）</span>
            </label>

            {pinned.length === 0 ? (
              <p className="text-xs text-ink-2 px-3 py-2.5 rounded-lg bg-paper/60 border border-dashed border-rule">
                发起第一轮对话后，系统会自动提炼关键研究约束与结论到这里；你也可以点击上方「AI 重新提炼」或在下方补充。
              </p>
            ) : (
              <ul className="space-y-2">
                {pinned.map((item, idx) => (
                  <li
                    key={idx}
                    className="flex items-center gap-2 px-3 py-1.5 rounded-lg border border-rule bg-paper/50 focus-within:border-accent focus-within:bg-sheet transition-colors"
                  >
                    <input
                      type="text"
                      value={item}
                      onChange={(e) => updatePinAt(idx, e.target.value)}
                      className="flex-1 bg-transparent text-xs text-ink focus:outline-none py-0.5"
                    />
                    <button
                      type="button"
                      onClick={() => removePinAt(idx)}
                      className="p-1 rounded text-ink-2 hover:text-unsupported hover:bg-red-50 shrink-0 transition-colors"
                      title="移除该条记忆"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="flex gap-2 pt-1">
              <input
                value={newPin}
                onChange={(e) => setNewPin(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && addPin()}
                placeholder="可选：手动补充一条持久要求或结论（按回车添加）"
                className="flex-1 px-3 py-1.5 text-xs border border-rule rounded-lg bg-sheet focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15"
              />
              <button
                type="button"
                onClick={addPin}
                disabled={!newPin.trim()}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-rule bg-paper hover:bg-sheet text-ink text-xs font-medium disabled:opacity-40 transition-colors"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>补充</span>
              </button>
            </div>
          </div>

          {/* Rolling summary */}
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-ink">
              会话研究摘要（系统自动维护，可直接修改）
            </label>
            <textarea
              rows={5}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="每轮对话结束后，系统会自动将讨论过的论文实体、方法与阶段结论整理到此区域…"
              className="w-full p-3 text-xs border border-rule rounded-lg bg-sheet leading-relaxed resize-y focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15"
            />
          </div>
        </div>

        <footer className="px-5 py-3.5 border-t border-rule/80 bg-paper/50 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-lg border border-rule bg-sheet text-xs font-medium text-ink-2 hover:text-ink transition-colors"
          >
            取消
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="px-4 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium transition-colors disabled:opacity-40"
          >
            {saving ? "保存中…" : "保存修改"}
          </button>
        </footer>
      </div>
    </div>
  );
}
