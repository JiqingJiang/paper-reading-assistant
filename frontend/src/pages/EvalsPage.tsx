import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, BookmarkPlus, ChevronRight, FlaskConical, Play, X } from "lucide-react";
import { apiRequest } from "@/api/client";

interface CategoryStats {
  count: number;
  recall_at_8: number;
  all_evidence_recall: number;
  mrr: number;
  answer_f1: number;
}

interface EvalRunMetrics {
  recall_at_8?: number;
  all_evidence_recall_at_8?: number;
  mrr?: number;
  ndcg_at_8?: number;
  citation_precision?: number;
  refusal_f1?: number;
  tool_accuracy?: number;
  avg_latency_ms?: number;
  item_count?: number;
  by_category?: Record<string, CategoryStats>;
  ragas_enabled?: boolean;
  ragas_faithfulness?: number | null;
  ragas_answer_relevancy?: number | null;
  ragas_context_precision?: number | null;
  ragas_context_recall?: number | null;
}

interface EvalRunRow {
  id: string;
  name: string;
  dataset: string;
  git_commit: string;
  config_hash: string;
  status: string;
  metrics: EvalRunMetrics;
  created_at: string;
}

interface EvalDatasetRow {
  name: string;
  item_count: number;
}

interface EvalItemRow {
  id: string;
  item_id: string;
  input: {
    question?: string;
    type?: string;
    standalone_query?: string | null;
    gold_answer?: string;
  };
  output: {
    refused?: boolean;
    used_tools?: string[];
    pred_answer?: string;
    retrieved_preview?: Array<{ paper: string; page: number; score: number; snippet: string }>;
  };
  scores: {
    max_score?: number;
    recall_at_8?: number | null;
    all_evidence_recall?: number | null;
    mrr?: number | null;
    answer_f1?: number | null;
    citation_precision?: number | null;
    ragas?: Record<string, number | null> | null;
    latency_ms?: number;
  };
  judge_reason: string;
}

interface TraceSummary {
  total_traces: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  avg_ttft_ms: number;
  refusal_rate: number;
  citation_support_rate: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  model_distribution: Record<string, number>;
}

interface TraceRow {
  trace_id: string;
  message_id: string;
  session_id: string;
  session_title: string;
  created_at: string;
  query: string;
  standalone_query: string;
  answer_preview: string;
  route: string;
  status: string;
  model: string;
  provider: string;
  thinking_depth: string;
  methodology: string | null;
  agent_step_count: number;
  evidence_count: number;
  max_score: number | null;
  latency_ms: number;
  ttft_ms: number | null;
  timings_ms: Record<string, number>;
  usage: Record<string, number | string>;
  verdicts_summary: Record<string, number>;
  added_to_eval: boolean;
}

interface TraceDetail {
  trace_id: string;
  message_id: string;
  session_title: string;
  created_at: string;
  model: string;
  prompt_version: string;
  status: string;
  latency_ms: number;
  query: string;
  standalone_query: string;
  queries: string[];
  route: string;
  plan_reason: string;
  methodology: string | null;
  provider: string;
  thinking_depth: string;
  thinking_text: string;
  agent_steps: Array<{
    step_no: number;
    thought: string;
    tool_name: string;
    tool_args: Record<string, unknown>;
    observation_summary: string;
    latency_ms: number;
    status: string;
  }>;
  evidences_detail: Array<{
    id: number;
    paper_short: string;
    kind: string;
    page: number;
    section: string;
    dense_score: number;
    sparse_score: number;
    rrf_score: number;
    rerank_score: number;
    snippet: string;
  }>;
  verdicts_summary: Record<string, number>;
  system_prompt_preview: string;
  user_prompt_preview: string;
  answer: string;
  usage: Record<string, number | string>;
  timings_ms: Record<string, number>;
  max_score: number | null;
}

const pct = (v: number | null | undefined) =>
  typeof v === "number" ? `${(v * 100).toFixed(1)}%` : "—";

const CATEGORY_LABELS: Record<string, string> = {
  factual: "事实定位",
  table_numeric: "表格数值",
  figure_visual: "图表理解",
  coreference: "多轮指代",
  multi_fragment: "多片段综合",
  cross_lingual: "跨语言",
  multihop: "多跳推理",
  unanswerable: "边界拒答",
};

export function EvalsPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"evals" | "traces">("evals");

  // Evals state
  const [dataset, setDataset] = useState("arxiv_bench30");
  const [name, setName] = useState("arxiv-bench-run");
  const [chunkStrategy, setChunkStrategy] = useState<"structure" | "fixed">("structure");
  const [agentMode, setAgentMode] = useState<"auto" | "fast" | "agentic">("auto");
  const [useLlmRagas, setUseLlmRagas] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  // Traces state
  const [routeFilter, setRouteFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [selectedTraceMsgId, setSelectedTraceMsgId] = useState<string | null>(null);
  const [promoteToast, setPromoteToast] = useState<string>("");

  const { data: datasets = [] } = useQuery({
    queryKey: ["eval-datasets"],
    queryFn: () => apiRequest<EvalDatasetRow[]>("/evals/datasets"),
  });

  const { data: runs = [], isLoading: runsLoading } = useQuery({
    queryKey: ["eval-runs"],
    queryFn: () => apiRequest<EvalRunRow[]>("/evals/runs"),
  });

  const { data: runItems = [], isLoading: itemsLoading } = useQuery({
    queryKey: ["eval-run-items", selectedRunId],
    queryFn: () => apiRequest<EvalItemRow[]>(`/evals/runs/${selectedRunId}/items`),
    enabled: Boolean(selectedRunId),
  });

  const { data: traceData, isLoading: tracesLoading } = useQuery({
    queryKey: ["admin-traces", routeFilter, statusFilter],
    queryFn: () => {
      const qs = new URLSearchParams({ limit: "60" });
      if (routeFilter) qs.set("route", routeFilter);
      if (statusFilter) qs.set("status", statusFilter);
      return apiRequest<{ summary: TraceSummary; items: TraceRow[] }>(
        `/admin/traces?${qs.toString()}`
      );
    },
    enabled: tab === "traces",
  });

  const { data: traceDetail, isLoading: detailLoading } = useQuery({
    queryKey: ["admin-trace-detail", selectedTraceMsgId],
    queryFn: () => apiRequest<TraceDetail>(`/admin/traces/${selectedTraceMsgId}/detail`),
    enabled: Boolean(selectedTraceMsgId),
  });

  const runMutation = useMutation({
    mutationFn: () =>
      apiRequest("/evals/runs", {
        method: "POST",
        body: JSON.stringify({
          dataset,
          name,
          config: {
            chunk_strategy: chunkStrategy,
            agent_mode: agentMode,
            use_llm: useLlmRagas,
            use_ragas: useLlmRagas,
          },
        }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["eval-runs"] }),
  });

  const promoteMutation = useMutation({
    mutationFn: (messageId: string) =>
      apiRequest<{ dataset: string; item: { id: string } }>(
        `/admin/traces/${messageId}/promote-to-eval`,
        {
          method: "POST",
          body: JSON.stringify({ gold_answer: "", type: "factual" }),
        }
      ),
    onSuccess: (res) => {
      setPromoteToast(`已加入评测集 badcases（编号 ${res.item.id}）`);
      qc.invalidateQueries({ queryKey: ["admin-traces"] });
      qc.invalidateQueries({ queryKey: ["eval-datasets"] });
      setTimeout(() => setPromoteToast(""), 3000);
    },
  });

  const selectedRun = runs.find((r) => r.id === selectedRunId) || null;

  return (
    <div className="p-8 max-w-[1380px] mx-auto space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[20px] font-semibold text-ink">评测与链路监控台</h1>
          <p className="text-xs text-ink-2 mt-0.5">
            离线多维度基准评测（含官方 RAGAS 忠实度与相关性）+ 线上对话 Trace、Agent 决策与瓶颈诊断
          </p>
        </div>

        <div className="inline-flex rounded-[8px] border border-rule bg-sheet p-1 text-xs">
          <button
            type="button"
            onClick={() => setTab("evals")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] font-medium transition ${
              tab === "evals" ? "bg-accent text-white" : "text-ink-2 hover:text-ink"
            }`}
          >
            <FlaskConical className="w-3.5 h-3.5" />
            <span>离线评测与 RAGAS</span>
          </button>
          <button
            type="button"
            onClick={() => setTab("traces")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] font-medium transition ${
              tab === "traces" ? "bg-accent text-white" : "text-ink-2 hover:text-ink"
            }`}
          >
            <Activity className="w-3.5 h-3.5" />
            <span>链路监控与 Trace</span>
          </button>
        </div>
      </header>

      {tab === "evals" ? (
        <>
          <section className="p-4 rounded-[8px] border border-rule bg-sheet flex flex-wrap items-center gap-3 text-xs">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="运行名称"
              className="px-3 py-1.5 border border-rule rounded-[6px] w-44"
            />
            <select
              value={dataset}
              onChange={(e) => setDataset(e.target.value)}
              className="px-3 py-1.5 border border-rule rounded-[6px] bg-sheet"
            >
              {datasets.length > 0 ? (
                datasets.map((d) => (
                  <option key={d.name} value={d.name}>
                    数据集：{d.name} ({d.item_count} 题)
                  </option>
                ))
              ) : (
                <>
                  <option value="arxiv_bench30">数据集：arxiv_bench30 (30 题)</option>
                  <option value="smoke20">数据集：smoke20 (20 题)</option>
                </>
              )}
            </select>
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
              <option value="fast">范式：Fast RAG</option>
              <option value="agentic">范式：Agentic RAG</option>
            </select>
            <label className="inline-flex items-center gap-1.5 text-ink-2 cursor-pointer select-none px-2">
              <input
                type="checkbox"
                checked={useLlmRagas}
                onChange={(e) => setUseLlmRagas(e.target.checked)}
                className="accent-accent"
              />
              <span>启用真大模型 + 官方 RAGAS 评分</span>
            </label>
            <button
              type="button"
              disabled={runMutation.isPending}
              onClick={() => runMutation.mutate()}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-[6px] bg-accent text-white font-medium disabled:opacity-40 ml-auto"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{runMutation.isPending ? "评测运行中…" : `运行 ${dataset}`}</span>
            </button>
          </section>

          <section className="bg-sheet border border-rule rounded-[8px] overflow-x-auto">
            {runsLoading ? (
              <div className="p-6 text-xs text-ink-2">正在加载评测记录…</div>
            ) : runs.length === 0 ? (
              <div className="p-10 text-center text-xs text-ink-2">
                尚未运行过网页评测。选择上方数据集并点击运行即可生成对比基线。
              </div>
            ) : (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-rule bg-paper/60 text-ink-2">
                    <th className="py-2.5 px-4 font-medium">名称</th>
                    <th className="py-2.5 px-3 font-medium">数据集</th>
                    <th className="py-2.5 px-3 font-medium">Recall@8</th>
                    <th className="py-2.5 px-3 font-medium">全证据命中</th>
                    <th className="py-2.5 px-3 font-medium">MRR</th>
                    <th className="py-2.5 px-3 font-medium">拒答 F1</th>
                    <th className="py-2.5 px-3 font-medium">RAGAS 忠实度</th>
                    <th className="py-2.5 px-3 font-medium">RAGAS 相关性</th>
                    <th className="py-2.5 px-3 font-medium">平均耗时</th>
                    <th className="py-2.5 px-4 font-medium">明细</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {runs.map((r) => (
                    <tr
                      key={r.id}
                      onClick={() => setSelectedRunId(r.id === selectedRunId ? null : r.id)}
                      className={`cursor-pointer hover:bg-paper/50 ${
                        selectedRunId === r.id ? "bg-paper/70" : ""
                      }`}
                    >
                      <td className="py-3 px-4 font-medium text-ink">{r.name}</td>
                      <td className="py-3 px-3 text-ink-2">{r.dataset}</td>
                      <td className="py-3 px-3 font-mono text-accent">
                        {pct(r.metrics?.recall_at_8)}
                      </td>
                      <td className="py-3 px-3 font-mono">
                        {pct(r.metrics?.all_evidence_recall_at_8)}
                      </td>
                      <td className="py-3 px-3 font-mono">{pct(r.metrics?.mrr)}</td>
                      <td className="py-3 px-3 font-mono">{pct(r.metrics?.refusal_f1)}</td>
                      <td className="py-3 px-3 font-mono text-emerald-700">
                        {pct(r.metrics?.ragas_faithfulness)}
                      </td>
                      <td className="py-3 px-3 font-mono text-emerald-700">
                        {pct(r.metrics?.ragas_answer_relevancy)}
                      </td>
                      <td className="py-3 px-3 font-mono text-ink-2">
                        {r.metrics?.avg_latency_ms ?? 0} ms
                      </td>
                      <td className="py-3 px-4 text-accent">
                        <span className="inline-flex items-center gap-0.5">
                          查看 <ChevronRight className="w-3.5 h-3.5" />
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          {selectedRun && (
            <section className="bg-sheet border border-rule rounded-[8px] p-5 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-ink">
                    评测明细：{selectedRun.name}（{selectedRun.dataset}）
                  </h2>
                  <p className="text-xs text-ink-2 mt-0.5">
                    Commit {selectedRun.git_commit} · Config {selectedRun.config_hash}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedRunId(null)}
                  className="p-1 text-ink-2 hover:text-ink"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              {selectedRun.metrics?.by_category &&
                Object.keys(selectedRun.metrics.by_category).length > 0 && (
                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2.5">
                    {Object.entries(selectedRun.metrics.by_category).map(([cat, st]) => (
                      <div
                        key={cat}
                        className="p-3 rounded-[6px] border border-rule bg-paper/40 text-xs"
                      >
                        <div className="font-medium text-ink">
                          {CATEGORY_LABELS[cat] || cat} ({st.count})
                        </div>
                        <div className="mt-1 font-mono text-accent">
                          Recall@8: {pct(st.recall_at_8)}
                        </div>
                        <div className="font-mono text-ink-2">
                          全证据: {pct(st.all_evidence_recall)}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

              {itemsLoading ? (
                <div className="text-xs text-ink-2">正在加载逐题结果…</div>
              ) : (
                <div className="overflow-x-auto border border-rule rounded-[6px]">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-rule bg-paper/60 text-ink-2">
                        <th className="py-2 px-3">ID</th>
                        <th className="py-2 px-3">题型</th>
                        <th className="py-2 px-3">问题与回答</th>
                        <th className="py-2 px-3">Recall@8</th>
                        <th className="py-2 px-3">工具</th>
                        <th className="py-2 px-3">RAGAS</th>
                        <th className="py-2 px-3">耗时</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-rule">
                      {runItems.map((it) => (
                        <tr key={it.id} className="align-top hover:bg-paper/30">
                          <td className="py-2.5 px-3 font-mono text-ink-2">{it.item_id}</td>
                          <td className="py-2.5 px-3 whitespace-nowrap">
                            <span className="px-1.5 py-0.5 rounded bg-paper border border-rule">
                              {CATEGORY_LABELS[it.input?.type || ""] || it.input?.type}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 max-w-md space-y-1">
                            <div className="font-medium text-ink">{it.input?.question}</div>
                            {it.output?.refused ? (
                              <div className="text-amber-700">已拒答</div>
                            ) : (
                              it.output?.pred_answer && (
                                <div className="text-ink-2 line-clamp-2">
                                  答：{it.output.pred_answer}
                                </div>
                              )
                            )}
                          </td>
                          <td className="py-2.5 px-3 font-mono">
                            {pct(it.scores?.recall_at_8)}
                            {typeof it.scores?.all_evidence_recall === "number" && (
                              <div className="text-[11px] text-ink-2">
                                全中 {pct(it.scores.all_evidence_recall)}
                              </div>
                            )}
                          </td>
                          <td className="py-2.5 px-3 font-mono text-[11px] text-ink-2">
                            {(it.output?.used_tools || []).join(", ") || "fast_rag"}
                          </td>
                          <td className="py-2.5 px-3 font-mono text-[11px]">
                            {it.scores?.ragas ? (
                              <div className="space-y-0.5 text-emerald-700">
                                <div>忠实 {pct(it.scores.ragas.faithfulness)}</div>
                                <div>相关 {pct(it.scores.ragas.answer_relevancy)}</div>
                              </div>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="py-2.5 px-3 font-mono text-ink-2">
                            {it.scores?.latency_ms ?? 0} ms
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}
        </>
      ) : (
        <>
          {promoteToast && (
            <div className="px-4 py-2 rounded-[6px] bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs">
              {promoteToast}
            </div>
          )}

          {traceData?.summary && (
            <section className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              <div className="p-3.5 rounded-[8px] border border-rule bg-sheet">
                <div className="text-[11px] text-ink-2">监控请求数</div>
                <div className="text-lg font-semibold font-mono text-ink mt-1">
                  {traceData.summary.total_traces}
                </div>
              </div>
              <div className="p-3.5 rounded-[8px] border border-rule bg-sheet">
                <div className="text-[11px] text-ink-2">平均耗时 / P95</div>
                <div className="text-lg font-semibold font-mono text-ink mt-1">
                  {traceData.summary.avg_latency_ms} / {traceData.summary.p95_latency_ms} ms
                </div>
              </div>
              <div className="p-3.5 rounded-[8px] border border-rule bg-sheet">
                <div className="text-[11px] text-ink-2">平均首字延迟 (TTFT)</div>
                <div className="text-lg font-semibold font-mono text-accent mt-1">
                  {traceData.summary.avg_ttft_ms} ms
                </div>
              </div>
              <div className="p-3.5 rounded-[8px] border border-rule bg-sheet">
                <div className="text-[11px] text-ink-2">引用核验通过率</div>
                <div className="text-lg font-semibold font-mono text-emerald-700 mt-1">
                  {pct(traceData.summary.citation_support_rate)}
                </div>
              </div>
              <div className="p-3.5 rounded-[8px] border border-rule bg-sheet">
                <div className="text-[11px] text-ink-2">拒答率</div>
                <div className="text-lg font-semibold font-mono text-amber-700 mt-1">
                  {pct(traceData.summary.refusal_rate)}
                </div>
              </div>
              <div className="p-3.5 rounded-[8px] border border-rule bg-sheet">
                <div className="text-[11px] text-ink-2">累计 Token（入/出）</div>
                <div className="text-sm font-semibold font-mono text-ink mt-1.5">
                  {traceData.summary.total_prompt_tokens} /{" "}
                  {traceData.summary.total_completion_tokens}
                </div>
              </div>
            </section>
          )}

          <section className="p-3.5 rounded-[8px] border border-rule bg-sheet flex flex-wrap items-center gap-3 text-xs">
            <select
              value={routeFilter}
              onChange={(e) => setRouteFilter(e.target.value)}
              className="px-3 py-1.5 border border-rule rounded-[6px] bg-sheet"
            >
              <option value="">全部路由模式</option>
              <option value="fast_rag">Fast RAG</option>
              <option value="agentic">Agentic RAG</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-1.5 border border-rule rounded-[6px] bg-sheet"
            >
              <option value="">全部状态</option>
              <option value="complete">正常完成</option>
              <option value="refused">已拒答</option>
            </select>
          </section>

          <section className="bg-sheet border border-rule rounded-[8px] overflow-x-auto">
            {tracesLoading ? (
              <div className="p-6 text-xs text-ink-2">正在加载对话链路记录…</div>
            ) : !traceData || traceData.items.length === 0 ? (
              <div className="p-10 text-center text-xs text-ink-2">
                暂无问答 Trace 记录。在论文阅读页或跨篇对话中提问后，这里会自动展示完整决策与耗时。
              </div>
            ) : (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-rule bg-paper/60 text-ink-2">
                    <th className="py-2.5 px-4 font-medium">问题与会话</th>
                    <th className="py-2.5 px-3 font-medium">路由 / 步数</th>
                    <th className="py-2.5 px-3 font-medium">模型</th>
                    <th className="py-2.5 px-3 font-medium">最高相关分</th>
                    <th className="py-2.5 px-3 font-medium">状态</th>
                    <th className="py-2.5 px-3 font-medium">TTFT / 总耗时</th>
                    <th className="py-2.5 px-4 font-medium">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {traceData.items.map((t) => (
                    <tr
                      key={t.trace_id}
                      onClick={() => setSelectedTraceMsgId(t.message_id)}
                      className={`cursor-pointer hover:bg-paper/50 ${
                        selectedTraceMsgId === t.message_id ? "bg-paper/70" : ""
                      }`}
                    >
                      <td className="py-3 px-4 max-w-md">
                        <div className="font-medium text-ink line-clamp-1">
                          {t.query || "(无原始提问记录)"}
                        </div>
                        <div className="text-[11px] text-ink-2 mt-0.5">
                          {t.session_title} · {new Date(t.created_at).toLocaleString()}
                        </div>
                      </td>
                      <td className="py-3 px-3 font-mono">
                        {t.route}
                        {t.agent_step_count > 0 && (
                          <span className="text-ink-2"> ({t.agent_step_count}步)</span>
                        )}
                      </td>
                      <td className="py-3 px-3 font-mono text-ink-2">{t.model}</td>
                      <td className="py-3 px-3 font-mono">
                        {typeof t.max_score === "number" ? t.max_score.toFixed(3) : "—"}
                      </td>
                      <td className="py-3 px-3">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] ${
                            t.status === "refused"
                              ? "bg-amber-50 text-amber-800 border border-amber-200"
                              : "bg-emerald-50 text-emerald-800 border border-emerald-200"
                          }`}
                        >
                          {t.status}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono text-ink-2">
                        {t.ttft_ms ?? 0} / {t.latency_ms} ms
                      </td>
                      <td className="py-3 px-4 text-accent">查看 Trace</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          {selectedTraceMsgId && (
            <section className="bg-sheet border border-rule rounded-[8px] p-5 space-y-5">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <h2 className="text-sm font-semibold text-ink">单次问答全链路 Trace 诊断</h2>
                  {traceDetail && (
                    <p className="text-xs text-ink-2 mt-0.5">
                      模型 {traceDetail.model} · 路由 {traceDetail.route} · 思考深度{" "}
                      {traceDetail.thinking_depth} · 总耗时 {traceDetail.latency_ms} ms
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={promoteMutation.isPending}
                    onClick={() => promoteMutation.mutate(selectedTraceMsgId)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] border border-rule text-xs font-medium text-ink hover:bg-paper"
                  >
                    <BookmarkPlus className="w-3.5 h-3.5" />
                    <span>一键加入评测集</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedTraceMsgId(null)}
                    className="p-1 text-ink-2 hover:text-ink"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {detailLoading || !traceDetail ? (
                <div className="text-xs text-ink-2">正在加载 Trace 详情…</div>
              ) : (
                <div className="space-y-4 text-xs">
                  {/* Waterfall timings */}
                  <div className="p-3.5 rounded-[6px] border border-rule bg-paper/40 space-y-2">
                    <div className="font-semibold text-ink">1. 阶段耗时瀑布</div>
                    <div className="flex flex-wrap gap-2 font-mono">
                      {[
                        ["改写", traceDetail.timings_ms.rewrite_ms],
                        ["查询扩展", traceDetail.timings_ms.query_ms],
                        ["向量编码", traceDetail.timings_ms.embed_ms],
                        ["双路检索", traceDetail.timings_ms.search_ms],
                        ["重排", traceDetail.timings_ms.rerank_ms],
                        ["Agent 决策", traceDetail.timings_ms.agent_ms],
                        ["首字 TTFT", traceDetail.timings_ms.ttft_ms],
                        ["LLM 生成", traceDetail.timings_ms.llm_ms],
                        ["引用核验", traceDetail.timings_ms.verify_ms],
                        ["总计", traceDetail.timings_ms.total_ms ?? traceDetail.latency_ms],
                      ]
                        .filter(([, v]) => typeof v === "number" && v > 0)
                        .map(([label, v]) => (
                          <span
                            key={String(label)}
                            className="px-2 py-1 rounded bg-sheet border border-rule"
                          >
                            {label}: {v} ms
                          </span>
                        ))}
                    </div>
                  </div>

                  {/* Agent decision steps */}
                  {traceDetail.agent_steps.length > 0 && (
                    <div className="p-3.5 rounded-[6px] border border-rule bg-paper/40 space-y-2">
                      <div className="font-semibold text-ink">
                        2. Agent 决策与工具调用记录（{traceDetail.plan_reason || traceDetail.route}）
                      </div>
                      <div className="space-y-2">
                        {traceDetail.agent_steps.map((st) => (
                          <div
                            key={st.step_no}
                            className="p-2.5 rounded border border-rule bg-sheet space-y-1"
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-medium text-ink">
                                Step {st.step_no} ·{" "}
                                <code className="text-accent">{st.tool_name}</code>
                              </span>
                              <span className="font-mono text-ink-2">
                                {st.status} · {st.latency_ms} ms
                              </span>
                            </div>
                            <div className="text-ink-2">思考：{st.thought}</div>
                            <div className="font-mono text-[11px] text-ink-2">
                              入参：{JSON.stringify(st.tool_args)}
                            </div>
                            <div className="text-ink">返回：{st.observation_summary}</div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Retrieval 4-way scores */}
                  {traceDetail.evidences_detail.length > 0 && (
                    <div className="space-y-2">
                      <div className="font-semibold text-ink">
                        3. 召回证据四路打分（Dense / BM25 / RRF / Rerank）
                      </div>
                      <div className="overflow-x-auto border border-rule rounded-[6px]">
                        <table className="w-full text-left border-collapse text-xs">
                          <thead>
                            <tr className="border-b border-rule bg-paper/60 text-ink-2">
                              <th className="py-2 px-3">#</th>
                              <th className="py-2 px-3">来源与类型</th>
                              <th className="py-2 px-3">Dense</th>
                              <th className="py-2 px-3">BM25</th>
                              <th className="py-2 px-3">RRF</th>
                              <th className="py-2 px-3">Rerank</th>
                              <th className="py-2 px-3">片段预览</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-rule">
                            {traceDetail.evidences_detail.map((ev) => (
                              <tr key={ev.id} className="align-top">
                                <td className="py-2 px-3 font-mono">[{ev.id}]</td>
                                <td className="py-2 px-3 whitespace-nowrap">
                                  {ev.paper_short} p.{ev.page}{" "}
                                  <span className="text-ink-2">({ev.kind})</span>
                                </td>
                                <td className="py-2 px-3 font-mono">{ev.dense_score.toFixed(3)}</td>
                                <td className="py-2 px-3 font-mono">{ev.sparse_score.toFixed(3)}</td>
                                <td className="py-2 px-3 font-mono">{ev.rrf_score.toFixed(4)}</td>
                                <td className="py-2 px-3 font-mono text-accent">
                                  {ev.rerank_score.toFixed(3)}
                                </td>
                                <td className="py-2 px-3 text-ink-2 max-w-md">{ev.snippet}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  {/* Prompt & Answer Snapshot */}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                    <div className="p-3.5 rounded-[6px] border border-rule bg-paper/40 space-y-2">
                      <div className="font-semibold text-ink">4. 提问与上下文快照</div>
                      <div>
                        <span className="text-ink-2">原始问题：</span>
                        {traceDetail.query}
                      </div>
                      {traceDetail.standalone_query &&
                        traceDetail.standalone_query !== traceDetail.query && (
                          <div>
                            <span className="text-ink-2">改写后意图：</span>
                            {traceDetail.standalone_query}
                          </div>
                        )}
                      {traceDetail.user_prompt_preview && (
                        <details className="mt-2">
                          <summary className="cursor-pointer text-accent">
                            展开送入大模型的 User Prompt（含证据块）
                          </summary>
                          <pre className="mt-2 p-2.5 rounded bg-sheet border border-rule whitespace-pre-wrap text-[11px] max-h-60 overflow-y-auto">
                            {traceDetail.user_prompt_preview}
                          </pre>
                        </details>
                      )}
                    </div>
                    <div className="p-3.5 rounded-[6px] border border-rule bg-paper/40 space-y-2">
                      <div className="font-semibold text-ink">5. 模型回答与思考过程</div>
                      {traceDetail.thinking_text && (
                        <details>
                          <summary className="cursor-pointer text-ink-2">查看思考过程</summary>
                          <pre className="mt-1.5 p-2 rounded bg-sheet border border-rule whitespace-pre-wrap text-[11px] max-h-40 overflow-y-auto">
                            {traceDetail.thinking_text}
                          </pre>
                        </details>
                      )}
                      <div className="whitespace-pre-wrap text-ink leading-relaxed max-h-60 overflow-y-auto p-2.5 rounded bg-sheet border border-rule">
                        {traceDetail.answer}
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
