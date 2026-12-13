import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";

export function SettingsPage() {
  const user = useAuthStore((s) => s.user);
  const qc = useQueryClient();
  const isAdmin = user?.role === "admin";

  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com/v1");
  const [model, setModel] = useState("deepseek-chat");
  const [apiKey, setApiKey] = useState("");
  const [testMsg, setTestMsg] = useState<string | null>(null);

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

  const saveModel = useMutation({
    mutationFn: () =>
      apiRequest("/admin/model-settings", {
        method: "PUT",
        body: JSON.stringify({
          llm: { base_url: baseUrl, model, ...(apiKey ? { api_key: apiKey } : {}) },
        }),
      }),
    onSuccess: () => setTestMsg("模型配置已保存。"),
  });

  const testConn = useMutation({
    mutationFn: () =>
      apiRequest<{ ok: boolean; message: string }>("/admin/model-settings/test", {
        method: "POST",
        body: JSON.stringify({ base_url: baseUrl, api_key: apiKey, model }),
      }),
    onSuccess: (res) => setTestMsg(res.message),
  });

  return (
    <div className="p-8 max-w-3xl mx-auto space-y-6">
      <header>
        <h1 className="text-[20px] font-semibold text-ink">系统设置</h1>
        <p className="text-xs text-ink-2 mt-1">
          当前账号：{user?.display_name}（{user?.email} · {isAdmin ? "管理员" : "研究者"}）
        </p>
      </header>

      <div className="p-4 rounded-[8px] border border-rule bg-sheet text-xs text-ink-2">
        数据隐私说明：你上传的论文 PDF 仅存储在本地/部署服务器；调用外部 OpenAI 兼容模型 API 时，仅相关检索片段会发送给模型服务商。
      </div>

      {isAdmin && (
        <>
          <section className="p-5 rounded-[8px] border border-rule bg-sheet space-y-3">
            <h2 className="text-sm font-semibold text-ink">模型服务配置（OpenAI 兼容接口）</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <label className="space-y-1">
                <span className="text-ink-2">LLM Base URL</span>
                <input
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  className="w-full px-3 py-1.5 border border-rule rounded-[6px]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-ink-2">模型名称</span>
                <input
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  className="w-full px-3 py-1.5 border border-rule rounded-[6px]"
                />
              </label>
              <label className="space-y-1 md:col-span-2">
                <span className="text-ink-2">API Key（留空则沿用 .env 配置）</span>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="sk-..."
                  className="w-full px-3 py-1.5 border border-rule rounded-[6px]"
                />
              </label>
            </div>
            <div className="flex items-center gap-2 pt-1">
              <button
                type="button"
                onClick={() => saveModel.mutate()}
                className="px-3.5 py-1.5 rounded-[6px] bg-accent text-white text-xs font-medium"
              >
                保存配置
              </button>
              <button
                type="button"
                onClick={() => testConn.mutate()}
                className="px-3.5 py-1.5 rounded-[6px] border border-rule text-xs hover:bg-paper"
              >
                测试连通性
              </button>
              {testMsg && <span className="text-xs text-ink-2">{testMsg}</span>}
            </div>
          </section>

          <section className="p-5 rounded-[8px] border border-rule bg-sheet space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink">邀请码管理</h2>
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
        </>
      )}
    </div>
  );
}
