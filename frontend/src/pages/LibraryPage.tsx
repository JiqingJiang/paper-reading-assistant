import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Upload,
  Search,
  Trash2,
  FolderPlus,
  RotateCw,
  Pencil,
  FileText,
  CheckCircle2,
  Clock,
  FolderKanban,
  CloudUpload,
  Sparkles,
} from "lucide-react";
import { api, type PaperSummary } from "@/api/client";
import { trackEvent } from "@/api/telemetry";
import { EditPaperModal } from "@/components/EditPaperModal";
import { zhCN } from "@/i18n/zh-CN";

function PaperStatusCell({ paper }: { paper: PaperSummary }) {
  if (paper.status === "ready") {
    const score = paper.quality_score;
    const isLow = score !== null && score !== undefined && score < 60;
    return (
      <span
        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${
          isLow
            ? "border-amber-200 bg-amber-50 text-partial"
            : "border-emerald-200 bg-emerald-50 text-emerald-700"
        }`}
      >
        <span
          className={`w-1.5 h-1.5 rounded-full ${isLow ? "bg-amber-500" : "bg-emerald-500"}`}
        />
        <span>
          {score !== null && score !== undefined ? `质量 ${Math.round(score)}` : zhCN.library.statusReady}
        </span>
      </span>
    );
  }
  if (paper.status === "failed") {
    return (
      <span
        title={paper.error_message || ""}
        className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border border-red-200 bg-red-50 text-unsupported"
      >
        <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
        <span>{zhCN.library.statusFailed}</span>
      </span>
    );
  }
  return (
    <div className="w-36">
      <div className="flex items-center gap-1.5 text-xs text-ink-2 truncate mb-1">
        <span className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse shrink-0" />
        <span className="truncate">{paper.status_detail || zhCN.library.statusQueued}</span>
      </div>
      <div className="h-1.5 w-full bg-paper rounded-full overflow-hidden border border-rule/80">
        <div
          className="h-full saas-brand-gradient transition-all duration-300 rounded-full"
          style={{ width: `${Math.max(8, paper.progress)}%` }}
        />
      </div>
    </div>
  );
}

export function LibraryPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [targetCollectionId, setTargetCollectionId] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [editingPaper, setEditingPaper] = useState<PaperSummary | null>(null);
  const [uploadFeedback, setUploadFeedback] = useState<
    Array<{ filename: string; status: string; message?: string; paperId?: string }>
  >([]);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["papers", { q: search, status: statusFilter }],
    queryFn: () =>
      api.listPapers({
        q: search || undefined,
        status: statusFilter || undefined,
        page_size: 50,
      }),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      const hasInFlight = items.some((p) =>
        ["queued", "parsing", "indexing"].includes(p.status)
      );
      return hasInFlight ? 2500 : false;
    },
  });

  const { data: collections = [] } = useQuery({
    queryKey: ["collections"],
    queryFn: api.listCollections,
  });

  const uploadMutation = useMutation({
    mutationFn: api.uploadPapers,
    onSuccess: (res) => {
      setUploadFeedback(
        res.results.map((r) => ({
          filename: r.filename,
          status: r.status,
          message:
            r.status === "duplicate"
              ? zhCN.library.duplicateNotice
              : r.status === "created"
                ? "已加入解析队列"
                : r.error_message || "上传被拒绝",
          paperId: r.paper?.id,
        }))
      );
      queryClient.invalidateQueries({ queryKey: ["papers"] });
    },
  });

  const demoSampleMutation = useMutation({
    mutationFn: api.loadDemoSample,
    onSuccess: (res) => {
      trackEvent({
        event_type: "onboarding_sample_loaded",
        paper_id: res.paper.id,
        meta: { source: "library_onboarding" },
      });
      queryClient.invalidateQueries({ queryKey: ["papers"] });
      navigate(`/papers/${res.paper.id}`);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: api.deletePaper,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["papers"] });
      queryClient.invalidateQueries({ queryKey: ["collections"] });
    },
  });

  const addToColMutation = useMutation({
    mutationFn: ({ colId, paperIds }: { colId: string; paperIds: string[] }) =>
      api.addPapersToCollection(colId, paperIds),
    onSuccess: () => {
      setSelectedIds([]);
      setTargetCollectionId("");
      queryClient.invalidateQueries({ queryKey: ["collections"] });
    },
  });

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    uploadMutation.mutate(Array.from(fileList));
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const papers = data?.items ?? [];
  const readyCount = papers.filter((p) => p.status === "ready").length;
  const inFlightCount = papers.filter((p) =>
    ["queued", "parsing", "indexing"].includes(p.status)
  ).length;

  const stats = [
    {
      label: "文献总数",
      value: data?.total ?? 0,
      icon: FileText,
      tone: "bg-accent-soft text-accent",
    },
    {
      label: "已就绪可问答",
      value: readyCount,
      icon: CheckCircle2,
      tone: "bg-emerald-50 text-emerald-600",
    },
    {
      label: "解析队列中",
      value: inFlightCount,
      icon: Clock,
      tone: "bg-amber-50 text-amber-600",
    },
    {
      label: "研究课题",
      value: collections.length,
      icon: FolderKanban,
      tone: "bg-violet-50 text-violet-600",
    },
  ];

  return (
    <div
      className="min-h-full px-8 py-7 max-w-[1340px] mx-auto"
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setIsDragging(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        handleFiles(e.dataTransfer.files);
      }}
    >
      <header className="flex flex-wrap items-center justify-between gap-4 mb-6">
        <div>
          <h1 className="text-[24px] font-semibold tracking-tight text-ink">
            {zhCN.library.title}
          </h1>
          <p className="text-xs text-ink-2 mt-1">
            管理并精读你的学术 PDF 文献 · 点击任意标题进入三栏溯源阅读器
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            disabled={demoSampleMutation.isPending}
            onClick={() => demoSampleMutation.mutate()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-lg border border-accent/35 bg-accent-soft/70 hover:bg-accent-soft text-accent text-sm font-medium transition-all disabled:opacity-50"
          >
            <Sparkles className="w-4 h-4" />
            <span>{demoSampleMutation.isPending ? "正在载入样例…" : "体验样例论文"}</span>
          </button>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg saas-brand-gradient hover:brightness-105 active:scale-[0.99] text-white text-sm font-medium shadow-btn-primary transition-all"
          >
            <Upload className="w-4 h-4" />
            <span>上传 PDF</span>
          </button>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          className="hidden"
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </header>

      {/* KPI overview cards */}
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-3.5 mb-5">
        {stats.map(({ label, value, icon: Icon, tone }) => (
          <div
            key={label}
            className="bg-sheet border border-rule/80 rounded-xl px-4 py-3.5 shadow-card flex items-center justify-between"
          >
            <div>
              <div className="text-xs text-ink-2">{label}</div>
              <div className="text-2xl font-semibold tracking-tight text-ink tabular-nums mt-0.5">
                {value}
              </div>
            </div>
            <div className={`w-9 h-9 rounded-lg flex items-center justify-center ${tone}`}>
              <Icon className="w-4.5 h-4.5" strokeWidth={1.85} />
            </div>
          </div>
        ))}
      </section>

      {/* Drag-and-drop upload bar */}
      <div
        onClick={() => fileInputRef.current?.click()}
        className={`mb-5 px-4 py-3 rounded-xl border border-dashed cursor-pointer flex items-center justify-between text-xs transition-all ${
          isDragging
            ? "border-accent bg-accent-soft text-accent shadow-card-hover"
            : "border-rule bg-sheet text-ink-2 hover:border-accent/50 hover:bg-accent-soft/30 shadow-card"
        }`}
      >
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-lg bg-accent-soft text-accent flex items-center justify-center shrink-0">
            <CloudUpload className="w-4 h-4" />
          </div>
          <span>
            {uploadMutation.isPending ? "正在上传并校验 PDF…" : zhCN.library.uploadPrompt}
          </span>
        </div>
        <span className="px-2.5 py-1 rounded-md bg-accent-soft text-accent font-medium shrink-0">
          选择文件
        </span>
      </div>

      {uploadFeedback.length > 0 && (
        <div className="mb-5 p-3.5 rounded-xl border border-rule/90 bg-sheet shadow-card text-xs space-y-1.5">
          <div className="flex items-center justify-between font-medium text-ink">
            <span>本次上传结果</span>
            <button
              type="button"
              onClick={() => setUploadFeedback([])}
              className="text-ink-2 hover:text-ink"
            >
              关闭
            </button>
          </div>
          {uploadFeedback.map((item, idx) => (
            <div key={idx} className="flex items-center justify-between text-ink-2">
              <span className="truncate">{item.filename}</span>
              <div className="flex items-center gap-2 shrink-0">
                <span
                  className={
                    item.status === "rejected"
                      ? "text-unsupported"
                      : item.status === "duplicate"
                        ? "text-partial"
                        : "text-accent"
                  }
                >
                  {item.message}
                </span>
                {item.paperId && (
                  <Link to={`/papers/${item.paperId}`} className="text-accent font-medium underline">
                    查看
                  </Link>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Search, filter & batch action bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2.5 flex-1 min-w-[260px]">
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-ink-2 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={zhCN.library.searchPlaceholder}
              className="w-full pl-10 pr-3.5 py-2 border border-rule rounded-lg bg-sheet text-sm shadow-[0_1px_2px_rgba(15,23,42,0.03)] focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2 border border-rule rounded-lg bg-sheet text-sm text-ink shadow-[0_1px_2px_rgba(15,23,42,0.03)] focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15"
            aria-label="按解析状态筛选"
          >
            <option value="">{zhCN.library.allStatus}</option>
            <option value="ready">{zhCN.library.statusReady}</option>
            <option value="parsing">{zhCN.library.statusParsing}</option>
            <option value="queued">{zhCN.library.statusQueued}</option>
            <option value="failed">{zhCN.library.statusFailed}</option>
          </select>
        </div>

        {selectedIds.length > 0 && collections.length > 0 && (
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-accent-soft/70 border border-accent/20">
            <span className="text-xs font-medium text-accent">已选 {selectedIds.length} 篇</span>
            <select
              value={targetCollectionId}
              onChange={(e) => setTargetCollectionId(e.target.value)}
              className="px-2.5 py-1 border border-rule rounded-md bg-sheet text-xs"
            >
              <option value="">选择目标课题…</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!targetCollectionId || addToColMutation.isPending}
              onClick={() =>
                addToColMutation.mutate({ colId: targetCollectionId, paperIds: selectedIds })
              }
              className="inline-flex items-center gap-1 px-3 py-1 rounded-md bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-50"
            >
              <FolderPlus className="w-3.5 h-3.5" />
              <span>{zhCN.library.addToCollection}</span>
            </button>
          </div>
        )}
      </div>

      {/* Elevated SaaS table view */}
      <div className="bg-sheet border border-rule/80 rounded-xl shadow-card overflow-hidden">
        {isLoading ? (
          <div className="divide-y divide-rule/70">
            {[1, 2, 3, 4].map((n) => (
              <div key={n} className="px-5 py-4 flex items-center gap-4 animate-pulse">
                <div className="w-4 h-4 bg-paper rounded" />
                <div className="h-4 bg-paper rounded flex-1 max-w-md" />
                <div className="h-4 bg-paper rounded w-24" />
                <div className="h-4 bg-paper rounded w-16" />
              </div>
            ))}
          </div>
        ) : isError ? (
          <div className="p-10 text-center">
            <p className="text-sm text-unsupported mb-3">无法加载文献列表，请检查网络连接。</p>
            <button
              type="button"
              onClick={() => refetch()}
              className="px-3.5 py-1.5 rounded-lg border border-rule text-xs font-medium hover:bg-paper"
            >
              重试
            </button>
          </div>
        ) : papers.length === 0 ? (
          <div className="p-10 max-w-xl mx-auto text-center">
            <div className="w-11 h-11 rounded-xl bg-accent-soft text-accent flex items-center justify-center mx-auto mb-3">
              <Sparkles className="w-5 h-5" />
            </div>
            <p className="text-base font-semibold text-ink mb-1">
              3 分钟体验「可核验论文精读」闭环
            </p>
            <p className="text-xs text-ink-2 leading-relaxed mb-5">
              无需先配置模型 Key：点击下方一键载入内置样例论文，即可在离线模式下体验
              <strong className="text-ink">「回答 → 带核验状态角标 [1]✓ → 点击回跳原文荧光笔高亮」</strong>
              的完整溯源流程。
            </p>
            <div className="flex items-center justify-center gap-3">
              <button
                type="button"
                disabled={demoSampleMutation.isPending}
                onClick={() => demoSampleMutation.mutate()}
                className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg saas-brand-gradient text-white text-xs font-medium shadow-btn-primary hover:brightness-105 disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>{demoSampleMutation.isPending ? "正在生成并索引样例…" : "一键体验内置样例论文"}</span>
              </button>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="px-4 py-2.5 rounded-lg border border-rule bg-sheet hover:bg-paper text-ink text-xs font-medium"
              >
                上传自己的 PDF
              </button>
            </div>
          </div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-rule/80 bg-paper/70 text-[12px] text-ink-2">
                <th className="py-3 pl-5 pr-2 w-10">
                  <input
                    type="checkbox"
                    className="rounded accent-accent"
                    checked={selectedIds.length === papers.length && papers.length > 0}
                    onChange={(e) =>
                      setSelectedIds(e.target.checked ? papers.map((p) => p.id) : [])
                    }
                    aria-label="全选"
                  />
                </th>
                <th className="py-3 px-3 font-medium">标题</th>
                <th className="py-3 px-3 font-medium w-44">作者</th>
                <th className="py-3 px-3 font-medium w-16">年份</th>
                <th className="py-3 px-3 font-medium w-32">期刊 / 会议</th>
                <th className="py-3 px-3 font-medium w-40">状态 / 质量</th>
                <th className="py-3 px-3 font-medium w-32">标签</th>
                <th className="py-3 pl-2 pr-5 w-24 text-right font-medium">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule/60 text-sm">
              {papers.map((paper) => (
                <tr key={paper.id} className="group hover:bg-slate-50/90 transition-colors">
                  <td className="py-3.5 pl-5 pr-2 align-top">
                    <input
                      type="checkbox"
                      className="rounded accent-accent mt-0.5"
                      checked={selectedIds.includes(paper.id)}
                      onChange={() => toggleSelect(paper.id)}
                      aria-label={`选择 ${paper.title || paper.filename}`}
                    />
                  </td>
                  <td className="py-3.5 px-3 align-top">
                    <Link
                      to={`/papers/${paper.id}`}
                      className="font-medium text-ink group-hover:text-accent transition-colors block leading-snug"
                    >
                      {paper.title || paper.filename}
                    </Link>
                    <span className="text-xs text-ink-2 mt-0.5 block">
                      {paper.filename} · {paper.page_count} 页
                    </span>
                  </td>
                  <td className="py-3.5 px-3 align-top text-xs text-ink-2">
                    {paper.authors?.length ? paper.authors.slice(0, 2).join(", ") : "—"}
                  </td>
                  <td className="py-3.5 px-3 align-top text-xs text-ink-2 tabular-nums">
                    {paper.year ?? "—"}
                  </td>
                  <td className="py-3.5 px-3 align-top text-xs text-ink-2 truncate max-w-[140px]">
                    {paper.venue || "—"}
                  </td>
                  <td className="py-3.5 px-3 align-top">
                    <PaperStatusCell paper={paper} />
                  </td>
                  <td className="py-3.5 px-3 align-top">
                    <div className="flex flex-wrap gap-1">
                      {(paper.tags ?? []).map((t) => (
                        <span
                          key={t}
                          className="px-2 py-0.5 rounded-md bg-paper border border-rule/80 text-[11px] text-ink-2"
                        >
                          {t}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="py-3.5 pl-2 pr-5 align-top text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => setEditingPaper(paper)}
                      title="编辑文献信息"
                      className="p-1.5 rounded-md text-ink-2 hover:text-accent hover:bg-accent-soft mr-0.5 transition-colors"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    {paper.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => api.reparsePaper(paper.id, "high")}
                        title="重新解析（高精度）"
                        className="p-1.5 rounded-md text-ink-2 hover:text-accent hover:bg-accent-soft mr-0.5 transition-colors"
                      >
                        <RotateCw className="w-3.5 h-3.5" />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        if (
                          window.confirm(
                            `${zhCN.library.deleteConfirmTitle}\n${zhCN.library.deleteConfirmDesc}`
                          )
                        ) {
                          deleteMutation.mutate(paper.id);
                        }
                      }}
                      title="删除论文"
                      className="p-1.5 rounded-md text-ink-2 hover:text-unsupported hover:bg-red-50 transition-colors"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {editingPaper && (
        <EditPaperModal paper={editingPaper} onClose={() => setEditingPaper(null)} />
      )}
    </div>
  );
}
