import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { apiRequest } from "@/api/client";

interface EvalRunRow {
  id: string;
  name: string;
  dataset: string;
  git_commit: string;
  config_hash: string;
  status: string;
  metrics: Record<string, number>;
  created_at: string;
}

export function EvalsPage() {
  const qc = useQueryClient();
  const [name, setName] = useState("structure-default");
  const [chunkStrategy, setChunkStrategy] = useState<"structure" | "fixed">("structure");
  const [agentMode, setAgentMode] = useState<"auto" | "fast" | "agentic">("auto");

  const { data: runs = [], isLoading } = useQuery({
    queryKey: ["eval-runs"],
    queryFn: () => apiRequest<EvalRunRow[]>("/evals/runs"),
  });

  const runMutation = useMutation({
    mutationFn: () =>
      apiRequest("/evals/runs", {
        method: "POST",
        body: JSON.stringify({
          dataset: "smoke20",
          name,
          config: { chunk_strategy: chunkStrategy, agent_mode: agentMode },
        }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["eval-runs"] }),
  });

  return (
    <div className="p-8 max-w-[1320px] mx-auto space-y-6">
      <header>
        <h1 className="text-[20px] font-semibold text-ink">五层评测台</h1>
        <p className="text-xs text-ink-2 mt-0.5">
          对比不同切块策略、重排与 Agentic 范式在评测集上的量化指标（Recall@8、MRR、引用精确率、拒答 F1、工具准确率）
        </p>
      </header>

      <section className="p-4 rounded-[8px] border border-rule bg-sheet flex flex-wrap items-center gap-3 text-sm">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="运行名称"
          className="px-3 py-1.5 border border-rule rounded-[6px] w-48"
        />
        <select
          value={chunkStrategy}
          onChange={(e) => setChunkStrategy(e.target.value as "structure" | "fixed")}
          className="px-3 py-1.5 border border-rule rounded-[6px] bg-sheet"
        >
          <option value="structure">切块：结构感知 (structure)</option>
          <option value="fixed">切块：固定窗口 (fixed)</option>
        </select>
        <select
          value={agentMode}
          onChange={(e) => setAgentMode(e.target.value as "auto" | "fast" | "agentic")}
          className="px-3 py-1.5 border border-rule rounded-[6px] bg-sheet"
        >
          <option value="auto">路由：自适应 (auto)</option>
          <option value="fast">范式：单轮 Fast RAG</option>
          <option value="agentic">范式：Agentic RAG (LangGraph)</option>
        </select>
        <button
          type="button"
          disabled={runMutation.isPending}
          onClick={() => runMutation.mutate()}
          className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-[6px] bg-accent text-white text-sm font-medium disabled:opacity-40"
        >
          <Play className="w-3.5 h-3.5" />
          <span>{runMutation.isPending ? "正在运行 smoke20…" : "运行 smoke20 评测"}</span>
        </button>
      </section>

      <section className="bg-sheet border border-rule rounded-[8px] overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-xs text-ink-2">正在加载评测记录…</div>
        ) : runs.length === 0 ? (
          <div className="p-10 text-center text-xs text-ink-2">
            尚未运行过网页评测。点击上方“运行 smoke20 评测”生成首条对比基线。
          </div>
        ) : (
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-rule bg-paper/60 text-ink-2">
                <th className="py-2.5 px-4 font-medium">名称</th>
                <th className="py-2.5 px-3 font-medium">数据集</th>
                <th className="py-2.5 px-3 font-medium">Recall@8</th>
                <th className="py-2.5 px-3 font-medium">MRR</th>
                <th className="py-2.5 px-3 font-medium">引用精确率</th>
                <th className="py-2.5 px-3 font-medium">拒答 F1</th>
                <th className="py-2.5 px-3 font-medium">工具准确率</th>
                <th className="py-2.5 px-3 font-medium">平均耗时</th>
                <th className="py-2.5 px-4 font-medium">Commit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {runs.map((r) => (
                <tr key={r.id} className="hover:bg-paper/40">
                  <td className="py-3 px-4 font-medium text-ink">{r.name}</td>
                  <td className="py-3 px-3 text-ink-2">{r.dataset}</td>
                  <td className="py-3 px-3 font-mono text-accent">
                    {((r.metrics?.recall_at_8 ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-3 px-3 font-mono">
                    {((r.metrics?.mrr ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-3 px-3 font-mono">
                    {((r.metrics?.citation_precision ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-3 px-3 font-mono">
                    {((r.metrics?.refusal_f1 ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-3 px-3 font-mono">
                    {((r.metrics?.tool_accuracy ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-3 px-3 font-mono text-ink-2">
                    {r.metrics?.avg_latency_ms ?? 0} ms
                  </td>
                  <td className="py-3 px-4 font-mono text-ink-2">{r.git_commit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
