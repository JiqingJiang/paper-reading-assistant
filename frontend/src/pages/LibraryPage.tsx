import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock,
  CloudUpload,
  FileText,
  FolderPlus,
  LayoutGrid,
  List,
  Pencil,
  RotateCw,
  Search,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { api, type PaperSummary } from "@/api/client";
import { trackEvent } from "@/api/telemetry";
import { EditPaperModal } from "@/components/EditPaperModal";
import { zhCN } from "@/i18n/zh-CN";
import { useAuthStore } from "@/stores/authStore";

function PaperStatusBadge({ paper }: { paper: PaperSummary }) {
  if (paper.status === "ready") {
    const score = paper.quality_score;
    const isLow = score !== null && score !== undefined && score < 60;
    return (
      <span
        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${
          isLow
            ? "border-amber-200 bg-amber-50 text-partial"
            : "border-emerald-200/90 bg-emerald-50 text-emerald-700"
        }`}
      >
        <span
          className={`w-1.5 h-1.5 rounded-full ${isLow ? "bg-amber-500" : "bg-emerald-500"}`}
        />
        <span>
          {score !== null && score !== undefined
            ? `可精读 · ${Math.round(score)}分`
            : zhCN.library.statusReady}
        </span>
      </span>
    );
  }
  if (paper.status === "failed") {
    return (
      <span
        title={paper.error_message || ""}
        className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border border-red-200 bg-red-50 text-unsupported"
      >
        <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
        <span>{zhCN.library.statusFailed}</span>
      </span>
    );
  }
  return (
    <div className="w-36">
      <div className="flex items-center gap-1.5 text-[11px] text-ink-2 truncate mb-1">
        <span className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse shrink-0" />
        <span className="truncate">{paper.status_detail || zhCN.library.statusQueued}</span>
      </div>
      <div className="h-1.5 w-full bg-paper rounded-full overflow-hidden border border-rule/80">
        <div
          className="h-full saas-brand-gradient transition-all duration-300 rounded-full"
          style={{ width: `${Math.max(10, paper.progress)}%` }}
        />
      </div>
    </div>
  );
}

const COVER_TONES = [
  "from-blue-500/15 via-indigo-500/10 to-violet-500/15 text-accent",
  "from-violet-500/15 via-purple-500/10 to-fuchsia-500/15 text-violet-600",
  "from-emerald-500/15 via-teal-500/10 to-cyan-500/15 text-emerald-600",
  "from-amber-500/15 via-orange-500/10 to-rose-500/15 text-amber-600",
];

function getCoverTone(id: string): string {
  let hash = 0;
  for (let i = 0; i < id.length; i++) hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  return COVER_TONES[hash % COVER_TONES.length];
}

export function LibraryPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user } = useAuthStore();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");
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
  const totalCount = data?.total ?? 0;
  const readyCount = papers.filter((p) => p.status === "ready").length;
  const inFlightCount = papers.filter((p) =>
    ["queued", "parsing", "indexing"].includes(p.status)
  ).length;

  const firstName = user?.display_name?.trim() || "研究员";

  return (
    <div
      className="min-h-full px-6 lg:px-10 py-7 max-w-[1360px] mx-auto"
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
      {/* Consumer Hero Banner */}
      <section className="relative overflow-hidden rounded-3xl border border-rule/80 saas-hero-surface shadow-card px-7 py-6 mb-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-5">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-accent-soft text-accent text-[11px] font-semibold mb-2.5">
              <Sparkles className="w-3 h-3" />
              <span>每条 AI 结论都可一键回跳原文高亮验伪</span>
            </div>
            <h1 className="text-[26px] font-bold tracking-tight text-ink leading-snug">
              你好，{firstName}，今天想精读哪篇论文？
            </h1>
            <p className="text-[13px] text-ink-2 mt-1.5 leading-relaxed">
              拖入任意中英文双栏 PDF，自动解析正文、三线表与公式；也可以免配置 Key 一键载入样例论文，3 分钟体验完整溯源精读闭环。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <button
              type="button"
              disabled={demoSampleMutation.isPending}
              onClick={() => demoSampleMutation.mutate()}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border border-accent/25 bg-sheet/90 hover:bg-accent-soft text-accent text-sm font-medium shadow-sm transition-all disabled:opacity-50"
            >
              <Sparkles className="w-4 h-4" />
              <span>{demoSampleMutation.isPending ? "正在载入样例…" : "体验样例论文"}</span>
            </button>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl saas-brand-gradient hover:brightness-105 active:scale-[0.98] text-white text-sm font-semibold shadow-btn-primary transition-all"
            >
              <Upload className="w-4 h-4" />
              <span>上传 PDF 论文</span>
            </button>
          </div>
        </div>

        {/* Subtle inline workspace summary pills */}
        <div className="mt-5 pt-4 border-t border-rule/60 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-ink-2">
          <span className="inline-flex items-center gap-1.5">
            <FileText className="w-3.5 h-3.5 text-accent" />
            <span>
              文献库 <strong className="text-ink font-semibold tabular-nums">{totalCount}</strong> 篇
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
            <span>
              已就绪 <strong className="text-ink font-semibold tabular-nums">{readyCount}</strong> 篇
            </span>
          </span>
          {inFlightCount > 0 && (
            <span className="inline-flex items-center gap-1.5 text-accent">
              <Clock className="w-3.5 h-3.5 animate-pulse" />
              <span>
                解析中 <strong className="font-semibold tabular-nums">{inFlightCount}</strong> 篇
              </span>
            </span>
          )}
          <span className="inline-flex items-center gap-1.5">
            <BookOpen className="w-3.5 h-3.5 text-violet-600" />
            <span>
              研究课题{" "}
              <strong className="text-ink font-semibold tabular-nums">{collections.length}</strong> 个
            </span>
          </span>
          {isDragging && (
            <span className="ml-auto inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-accent text-white font-medium">
              <CloudUpload className="w-3.5 h-3.5" />
              <span>松开鼠标即可上传 PDF</span>
            </span>
          )}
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
      </section>

      {uploadFeedback.length > 0 && (
        <div className="mb-5 p-4 rounded-2xl border border-rule/90 bg-sheet shadow-card text-xs space-y-2">
          <div className="flex items-center justify-between font-semibold text-ink">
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
              <div className="flex items-center gap-2.5 shrink-0">
                <span
                  className={
                    item.status === "rejected"
                      ? "text-unsupported"
                      : item.status === "duplicate"
                        ? "text-partial"
                        : "text-accent font-medium"
                  }
                >
                  {item.message}
                </span>
                {item.paperId && (
                  <Link
                    to={`/papers/${item.paperId}`}
                    className="px-2.5 py-0.5 rounded-lg bg-accent-soft text-accent font-medium hover:bg-accent-soft-hover"
                  >
                    去精读 →
                  </Link>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Search, Filter & View Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <div className="flex items-center gap-2.5 flex-1 min-w-[260px]">
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-ink-2 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={zhCN.library.searchPlaceholder}
              className="w-full pl-10 pr-4 py-2.5 border border-rule/90 rounded-xl bg-sheet text-sm shadow-sm focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3.5 py-2.5 border border-rule/90 rounded-xl bg-sheet text-sm text-ink shadow-sm focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15"
            aria-label="按解析状态筛选"
          >
            <option value="">{zhCN.library.allStatus}</option>
            <option value="ready">{zhCN.library.statusReady}</option>
            <option value="parsing">{zhCN.library.statusParsing}</option>
            <option value="queued">{zhCN.library.statusQueued}</option>
            <option value="failed">{zhCN.library.statusFailed}</option>
          </select>
        </div>

        <div className="flex items-center gap-2.5">
          {selectedIds.length > 0 && collections.length > 0 && (
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-accent-soft border border-accent/20">
              <span className="text-xs font-semibold text-accent">
                已选 {selectedIds.length} 篇
              </span>
              <select
                value={targetCollectionId}
                onChange={(e) => setTargetCollectionId(e.target.value)}
                className="px-2.5 py-1 border border-rule rounded-lg bg-sheet text-xs"
              >
                <option value="">选择课题夹…</option>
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
                className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium disabled:opacity-50"
              >
                <FolderPlus className="w-3.5 h-3.5" />
                <span>{zhCN.library.addToCollection}</span>
              </button>
            </div>
          )}

          {/* Grid / List Toggle */}
          <div className="inline-flex items-center p-1 rounded-xl bg-sheet border border-rule/90 shadow-sm">
            <button
              type="button"
              onClick={() => setViewMode("grid")}
              title="卡片视图"
              aria-label="卡片视图"
              className={`p-1.5 rounded-lg transition-colors ${
                viewMode === "grid"
                  ? "bg-accent-soft text-accent"
                  : "text-ink-2 hover:text-ink"
              }`}
            >
              <LayoutGrid className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode("list")}
              title="列表视图"
              aria-label="列表视图"
              className={`p-1.5 rounded-lg transition-colors ${
                viewMode === "list"
                  ? "bg-accent-soft text-accent"
                  : "text-ink-2 hover:text-ink"
              }`}
            >
              <List className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Main Content */}
      {isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <div
              key={n}
              className="rounded-2xl border border-rule/80 bg-sheet p-5 shadow-card animate-pulse space-y-3"
            >
              <div className="flex items-center justify-between">
                <div className="w-9 h-9 rounded-xl bg-paper" />
                <div className="w-20 h-5 rounded-full bg-paper" />
              </div>
              <div className="h-4 bg-paper rounded w-4/5" />
              <div className="h-3 bg-paper rounded w-3/5" />
            </div>
          ))}
        </div>
      ) : isError ? (
        <div className="rounded-2xl border border-rule/80 bg-sheet p-12 text-center shadow-card">
          <p className="text-sm text-unsupported mb-3">无法加载文献列表，请检查网络连接。</p>
          <button
            type="button"
            onClick={() => refetch()}
            className="px-4 py-2 rounded-xl border border-rule text-xs font-medium hover:bg-paper"
          >
            重试
          </button>
        </div>
      ) : papers.length === 0 ? (
        <div className="rounded-3xl border border-rule/80 bg-sheet shadow-card p-10 text-center">
          <div className="max-w-2xl mx-auto">
            <div className="w-12 h-12 rounded-2xl saas-brand-gradient text-white flex items-center justify-center mx-auto mb-4 shadow-btn-primary">
              <Sparkles className="w-6 h-6" />
            </div>
            <h2 className="text-lg font-bold text-ink mb-1.5">
              3 分钟体验「可核验论文精读」闭环
            </h2>
            <p className="text-xs text-ink-2 leading-relaxed mb-6 max-w-lg mx-auto">
              无需先配置大模型 API Key：点击下方载入内置样例论文，立即体验完整的溯源阅读工作流。
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-7 text-left">
              {[
                { step: "01", title: "载入样例或 PDF", desc: "自动识别双栏顺序、三线表与公式结构" },
                { step: "02", title: "带状态角标回答", desc: "每条结论标明 ✓支持 / ~部分 / !未支持" },
                { step: "03", title: "一键回跳高亮", desc: "点击 [1] 350ms 荧光笔定位原文句段" },
              ].map((item) => (
                <div
                  key={item.step}
                  className="p-3.5 rounded-2xl bg-paper/80 border border-rule/70"
                >
                  <div className="text-[11px] font-bold text-accent mb-1">{item.step}</div>
                  <div className="text-xs font-semibold text-ink">{item.title}</div>
                  <div className="text-[11px] text-ink-2 mt-0.5 leading-relaxed">{item.desc}</div>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-center gap-3">
              <button
                type="button"
                disabled={demoSampleMutation.isPending}
                onClick={() => demoSampleMutation.mutate()}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl saas-brand-gradient text-white text-sm font-semibold shadow-btn-primary hover:brightness-105 disabled:opacity-50"
              >
                <Sparkles className="w-4 h-4" />
                <span>
                  {demoSampleMutation.isPending ? "正在生成并索引样例…" : "一键体验内置样例论文"}
                </span>
              </button>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="px-5 py-2.5 rounded-xl border border-rule bg-sheet hover:bg-paper text-ink text-sm font-medium"
              >
                上传自己的 PDF
              </button>
            </div>
          </div>
        </div>
      ) : viewMode === "grid" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {papers.map((paper) => {
            const checked = selectedIds.includes(paper.id);
            return (
              <article
                key={paper.id}
                className={`group relative flex flex-col rounded-2xl border bg-sheet p-5 shadow-card hover:shadow-card-hover hover:-translate-y-0.5 transition-all duration-200 ${
                  checked ? "border-accent ring-2 ring-accent/15" : "border-rule/80 hover:border-accent/35"
                }`}
              >
                {/* Top Row: Cover Icon + Status + Checkbox */}
                <div className="flex items-start justify-between gap-3 mb-3.5">
                  <div className="flex items-center gap-2.5">
                    <div
                      className={`w-10 h-10 rounded-xl bg-gradient-to-br flex items-center justify-center shrink-0 ${getCoverTone(paper.id)}`}
                    >
                      <FileText className="w-5 h-5" strokeWidth={1.85} />
                    </div>
                    <PaperStatusBadge paper={paper} />
                  </div>

                  <div className="flex items-center gap-1">
                    <input
                      type="checkbox"
                      className={`rounded accent-accent cursor-pointer transition-opacity ${
                        checked ? "opacity-100" : "opacity-0 group-hover:opacity-100"
                      }`}
                      checked={checked}
                      onChange={() => toggleSelect(paper.id)}
                      aria-label={`选择 ${paper.title || paper.filename}`}
                    />
                  </div>
                </div>

                {/* Title & Authors */}
                <Link
                  to={`/papers/${paper.id}`}
                  className="text-[15px] font-semibold text-ink group-hover:text-accent transition-colors line-clamp-2 leading-snug mb-1.5"
                >
                  {paper.title || paper.filename}
                </Link>
                <p className="text-xs text-ink-2 line-clamp-1 mb-3">
                  {paper.authors?.length ? paper.authors.slice(0, 3).join(", ") : paper.filename}
                </p>

                {/* Metadata pills */}
                <div className="flex flex-wrap items-center gap-1.5 mb-4">
                  {paper.year && (
                    <span className="px-2 py-0.5 rounded-md bg-paper text-[11px] font-medium text-ink-2 tabular-nums">
                      {paper.year}
                    </span>
                  )}
                  {paper.venue && (
                    <span className="px-2 py-0.5 rounded-md bg-paper text-[11px] text-ink-2 truncate max-w-[140px]">
                      {paper.venue}
                    </span>
                  )}
                  <span className="px-2 py-0.5 rounded-md bg-paper text-[11px] text-ink-2 tabular-nums">
                    {paper.page_count} 页
                  </span>
                  {(paper.tags ?? []).slice(0, 2).map((t) => (
                    <span
                      key={t}
                      className="px-2 py-0.5 rounded-md bg-accent-soft/70 text-[11px] text-accent"
                    >
                      #{t}
                    </span>
                  ))}
                </div>

                {/* Card Footer */}
                <div className="mt-auto pt-3 border-t border-rule/60 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => setEditingPaper(paper)}
                      title="编辑文献信息"
                      className="p-1.5 rounded-lg text-ink-2 hover:text-accent hover:bg-accent-soft transition-colors"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    {paper.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => api.reparsePaper(paper.id, "high")}
                        title="重新解析（高精度）"
                        className="p-1.5 rounded-lg text-ink-2 hover:text-accent hover:bg-accent-soft transition-colors"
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
                      className="p-1.5 rounded-lg text-ink-2 hover:text-unsupported hover:bg-red-50 transition-colors"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>

                  <Link
                    to={`/papers/${paper.id}`}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-paper group-hover:bg-accent-soft text-xs font-semibold text-ink group-hover:text-accent transition-colors"
                  >
                    <span>开始精读</span>
                    <ArrowRight className="w-3.5 h-3.5 transition-transform group-hover:translate-x-0.5" />
                  </Link>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        <div className="bg-sheet border border-rule/80 rounded-2xl shadow-card overflow-hidden">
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
                <th className="py-3 px-3 font-medium w-36">状态</th>
                <th className="py-3 pl-2 pr-5 w-28 text-right font-medium">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule/60 text-sm">
              {papers.map((paper) => (
                <tr key={paper.id} className="group hover:bg-paper/60 transition-colors">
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
                      className="font-semibold text-ink group-hover:text-accent transition-colors block leading-snug"
                    >
                      {paper.title || paper.filename}
                    </Link>
                    <span className="text-xs text-ink-2 mt-0.5 block">
                      {paper.filename} · {paper.page_count} 页
                      {paper.venue ? ` · ${paper.venue}` : ""}
                    </span>
                  </td>
                  <td className="py-3.5 px-3 align-top text-xs text-ink-2">
                    {paper.authors?.length ? paper.authors.slice(0, 2).join(", ") : "—"}
                  </td>
                  <td className="py-3.5 px-3 align-top text-xs text-ink-2 tabular-nums">
                    {paper.year ?? "—"}
                  </td>
                  <td className="py-3.5 px-3 align-top">
                    <PaperStatusBadge paper={paper} />
                  </td>
                  <td className="py-3.5 pl-2 pr-5 align-top text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => setEditingPaper(paper)}
                      title="编辑文献信息"
                      className="p-1.5 rounded-lg text-ink-2 hover:text-accent hover:bg-accent-soft mr-0.5 transition-colors"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    {paper.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => api.reparsePaper(paper.id, "high")}
                        title="重新解析（高精度）"
                        className="p-1.5 rounded-lg text-ink-2 hover:text-accent hover:bg-accent-soft mr-0.5 transition-colors"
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
                      className="p-1.5 rounded-lg text-ink-2 hover:text-unsupported hover:bg-red-50 transition-colors"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editingPaper && (
        <EditPaperModal paper={editingPaper} onClose={() => setEditingPaper(null)} />
      )}
    </div>
  );
}
