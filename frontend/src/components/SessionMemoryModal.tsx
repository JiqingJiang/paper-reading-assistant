import { useState } from "react";
import { Pin, Plus, Trash2, X } from "lucide-react";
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
  const [newPin, setNewPin] = useState("");
  const [saving, setSaving] = useState(false);

  const addPin = () => {
    const t = newPin.trim();
    if (!t) return;
    setPinned((prev) => [...prev, t]);
    setNewPin("");
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const nextSettings: Record<string, unknown> = {
        ...rawSettings,
        rolling_summary: summary.trim(),
        pinned_notes: pinned,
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
      className="fixed inset-0 z-50 bg-black/35 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl bg-sheet border border-rule rounded-[10px] shadow-xl overflow-hidden flex flex-col max-h-[85vh]"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="px-5 py-3.5 border-b border-rule bg-paper/50 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-ink">会话记忆与防截断设置</h2>
            <p className="text-xs text-ink-2 mt-0.5">
              钉选的约束与结论在长对话中永不被截断；也可随时修正系统自动压缩的早期摘要。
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

        <div className="p-5 overflow-y-auto space-y-5">
          {/* Pinned notes */}
          <div className="space-y-2">
            <label className="flex items-center gap-1.5 text-xs font-medium text-ink">
              <Pin className="w-3.5 h-3.5 text-accent" />
              <span>钉选持久约束 / 关键结论（全程置顶，永不被压缩）</span>
            </label>
            <div className="flex gap-2">
              <input
                value={newPin}
                onChange={(e) => setNewPin(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && addPin()}
                placeholder="例如：全程用中文回答，重点关注模拟电路 SPICE 收敛性"
                className="flex-1 px-3 py-1.5 text-xs border border-rule rounded-[6px] bg-paper/40"
              />
              <button
                type="button"
                onClick={addPin}
                disabled={!newPin.trim()}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-[6px] border border-accent/40 bg-[#e9f1ee] text-accent text-xs font-medium disabled:opacity-40"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>钉选</span>
              </button>
            </div>
            {pinned.length === 0 ? (
              <p className="text-[11px] text-ink-2">暂无钉选条目。</p>
            ) : (
              <ul className="space-y-1.5">
                {pinned.map((item, idx) => (
                  <li
                    key={idx}
                    className="flex items-start justify-between gap-2 px-3 py-2 rounded-[6px] border border-accent/25 bg-[#e9f1ee]/50 text-xs text-ink"
                  >
                    <span className="leading-relaxed">{item}</span>
                    <button
                      type="button"
                      onClick={() => setPinned((prev) => prev.filter((_, i) => i !== idx))}
                      className="p-0.5 text-ink-2 hover:text-unsupported shrink-0"
                      title="移除钉选"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Rolling summary */}
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-ink">
              早期对话自动压缩摘要（可手动修正）
            </label>
            <textarea
              rows={5}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="对话超过 3 轮后，系统会自动将早期讨论的论文实体与结论压缩到此区域…"
              className="w-full p-3 text-xs border border-rule rounded-[6px] bg-paper/40 leading-relaxed resize-y"
            />
          </div>
        </div>

        <footer className="px-5 py-3 border-t border-rule bg-paper/40 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 rounded-[6px] border border-rule text-xs text-ink-2 hover:text-ink"
          >
            取消
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="px-4 py-1.5 rounded-[6px] bg-accent hover:bg-[#1c463b] text-white text-xs font-medium disabled:opacity-40"
          >
            {saving ? "保存中…" : "保存记忆"}
          </button>
        </footer>
      </div>
    </div>
  );
}
