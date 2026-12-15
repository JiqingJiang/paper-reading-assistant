import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload, Search, Trash2, FolderPlus, RotateCw, Pencil } from "lucide-react";
import { api, type PaperSummary } from "@/api/client";
import { EditPaperModal } from "@/components/EditPaperModal";
import { zhCN } from "@/i18n/zh-CN";

function PaperStatusCell({ paper }: { paper: PaperSummary }) {
  if (paper.status === "ready") {
    const score = paper.quality_score;
    const isLow = score !== null && score !== undefined && score < 60;
    return (
      <span
        className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-[4px] text-xs border ${
          isLow
            ? "border-partial/40 bg-[#fdf6e7] text-partial"
            : "border-accent/25 bg-[#e9f1ee] text-accent"
        }`}
      >
        <span>{score !== null && score !== undefined ? `质量 ${Math.round(score)}` : zhCN.library.statusReady}</span>
      </span>
    );
  }
  if (paper.status === "failed") {
    return (
      <span
        title={paper.error_message || ""}
        className="inline-flex items-center px-2 py-0.5 rounded-[4px] text-xs border border-unsupported/30 bg-[#fef3f2] text-unsupported"
      >
        {zhCN.library.statusFailed}
      </span>
    );
  }
  return (
    <div className="w-36">
      <div className="text-xs text-ink-2 truncate mb-1">
        {paper.status_detail || zhCN.library.statusQueued}
      </div>
      <div className="h-1 w-full bg-paper rounded-full overflow-hidden border border-rule">
        <div
          className="h-full bg-accent transition-all duration-300"
          style={{ width: `${Math.max(8, paper.progress)}%` }}
        />
      </div>
    </div>
  );
}

export function LibraryPage() {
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

  return (
    <div
      className="min-h-full px-8 py-6 max-w-[1320px] mx-auto"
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
      <header className="flex items-center justify-between mb-5">
        <div>
          <h1 className="text-[20px] font-semibold text-ink">{zhCN.library.title}</h1>
          <p className="text-xs text-ink-2 mt-0.5">
            共 {data?.total ?? 0} 篇文献 · 点击标题进入阅读器
          </p>
        </div>
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-[6px] bg-accent hover:bg-[#1c463b] text-white text-sm font-medium"
        >
          <Upload className="w-4 h-4" />
          <span>上传 PDF</span>
        </button>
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

      {/* Collapsed single-line drag-and-drop bar (specs/08 §2) */}
      <div
        onClick={() => fileInputRef.current?.click()}
        className={`mb-4 px-4 py-2.5 rounded-[8px] border border-dashed cursor-pointer flex items-center justify-between text-xs transition-colors ${
          isDragging
            ? "border-accent bg-[#e9f1ee] text-accent"
            : "border-rule bg-sheet text-ink-2 hover:border-accent/60"
        }`}
      >
        <span>
          {uploadMutation.isPending ? "正在上传并校验 PDF…" : zhCN.library.uploadPrompt}
        </span>
        <span className="text-accent font-medium">选择文件</span>
      </div>

      {uploadFeedback.length > 0 && (
        <div className="mb-4 p-3 rounded-[8px] border border-rule bg-sheet text-xs space-y-1">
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
                  <Link to={`/papers/${item.paperId}`} className="text-accent underline">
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
          <div className="relative flex-1 max-w-sm">
            <Search className="w-4 h-4 text-ink-2 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={zhCN.library.searchPlaceholder}
              className="w-full pl-9 pr-3 py-1.5 border border-rule rounded-[6px] bg-sheet text-sm"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-1.5 border border-rule rounded-[6px] bg-sheet text-sm text-ink"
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
          <div className="flex items-center gap-2">
            <span className="text-xs text-ink-2">已选 {selectedIds.length} 篇</span>
            <select
              value={targetCollectionId}
              onChange={(e) => setTargetCollectionId(e.target.value)}
              className="px-2.5 py-1.5 border border-rule rounded-[6px] bg-sheet text-xs"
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
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-[6px] bg-accent text-white text-xs disabled:opacity-50"
            >
              <FolderPlus className="w-3.5 h-3.5" />
              <span>{zhCN.library.addToCollection}</span>
            </button>
          </div>
        )}
      </div>

      {/* Table view (specs/08 §2: tabular list, never card wall) */}
      <div className="bg-sheet border border-rule rounded-[8px] overflow-hidden">
        {isLoading ? (
          <div className="divide-y divide-rule">
            {[1, 2, 3, 4].map((n) => (
              <div key={n} className="px-4 py-3.5 flex items-center gap-4 animate-pulse">
                <div className="w-4 h-4 bg-paper rounded" />
                <div className="h-4 bg-paper rounded flex-1 max-w-md" />
                <div className="h-4 bg-paper rounded w-24" />
                <div className="h-4 bg-paper rounded w-16" />
              </div>
            ))}
          </div>
        ) : isError ? (
          <div className="p-8 text-center">
            <p className="text-sm text-unsupported mb-2">无法加载文献列表，请检查网络连接。</p>
            <button
              type="button"
              onClick={() => refetch()}
              className="px-3 py-1.5 rounded-[6px] border border-rule text-xs hover:bg-paper"
            >
              重试
            </button>
          </div>
        ) : papers.length === 0 ? (
          <div className="p-12 text-center">
            <p className="text-sm text-ink-2 mb-3">{zhCN.library.emptyState}</p>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="px-3.5 py-1.5 rounded-[6px] border border-rule text-xs text-ink hover:bg-paper"
            >
              选择本地 PDF 上传
            </button>
          </div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-rule bg-paper/60 text-xs text-ink-2">
                <th className="py-2.5 pl-4 pr-2 w-9">
                  <input
                    type="checkbox"
                    checked={selectedIds.length === papers.length && papers.length > 0}
                    onChange={(e) =>
                      setSelectedIds(e.target.checked ? papers.map((p) => p.id) : [])
                    }
                    aria-label="全选"
                  />
                </th>
                <th className="py-2.5 px-3 font-medium">标题</th>
                <th className="py-2.5 px-3 font-medium w-44">作者</th>
                <th className="py-2.5 px-3 font-medium w-16">年份</th>
                <th className="py-2.5 px-3 font-medium w-32">期刊 / 会议</th>
                <th className="py-2.5 px-3 font-medium w-40">状态 / 质量</th>
                <th className="py-2.5 px-3 font-medium w-32">标签</th>
                <th className="py-2.5 pl-2 pr-4 w-20 text-right font-medium">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule text-sm">
              {papers.map((paper) => (
                <tr key={paper.id} className="hover:bg-paper/50 transition-colors">
                  <td className="py-3 pl-4 pr-2 align-top">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(paper.id)}
                      onChange={() => toggleSelect(paper.id)}
                      aria-label={`选择 ${paper.title || paper.filename}`}
                    />
                  </td>
                  <td className="py-3 px-3 align-top">
                    <Link
                      to={`/papers/${paper.id}`}
                      className="font-medium text-ink hover:text-accent block leading-snug"
                    >
                      {paper.title || paper.filename}
                    </Link>
                    <span className="text-xs text-ink-2">
                      {paper.filename} · {paper.page_count} 页
                    </span>
                  </td>
                  <td className="py-3 px-3 align-top text-xs text-ink-2">
                    {paper.authors?.length ? paper.authors.slice(0, 2).join(", ") : "—"}
                  </td>
                  <td className="py-3 px-3 align-top text-xs text-ink-2">{paper.year ?? "—"}</td>
                  <td className="py-3 px-3 align-top text-xs text-ink-2 truncate max-w-[140px]">
                    {paper.venue || "—"}
                  </td>
                  <td className="py-3 px-3 align-top">
                    <PaperStatusCell paper={paper} />
                  </td>
                  <td className="py-3 px-3 align-top">
                    <div className="flex flex-wrap gap-1">
                      {(paper.tags ?? []).map((t) => (
                        <span
                          key={t}
                          className="px-1.5 py-0.5 rounded-[4px] bg-paper border border-rule text-[11px] text-ink-2"
                        >
                          {t}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="py-3 pl-2 pr-4 align-top text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => setEditingPaper(paper)}
                      title="编辑文献信息"
                      className="p-1 text-ink-2 hover:text-accent mr-1"
                    >
                      <Pencil className="w-4 h-4" />
                    </button>
                    {paper.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => api.reparsePaper(paper.id, "high")}
                        title="重新解析（高精度）"
                        className="p-1 text-ink-2 hover:text-accent mr-1"
                      >
                        <RotateCw className="w-4 h-4" />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        if (window.confirm(`${zhCN.library.deleteConfirmTitle}\n${zhCN.library.deleteConfirmDesc}`)) {
                          deleteMutation.mutate(paper.id);
                        }
                      }}
                      title="删除论文"
                      className="p-1 text-ink-2 hover:text-unsupported"
                    >
                      <Trash2 className="w-4 h-4" />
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
