import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquareText, Trash2 } from "lucide-react";
import { api } from "@/api/client";
import { zhCN } from "@/i18n/zh-CN";

export function CollectionPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: collection, isLoading: loadingCol } = useQuery({
    queryKey: ["collection", id],
    queryFn: () => api.getCollection(id!),
    enabled: Boolean(id),
  });

  const { data: papersData, isLoading: loadingPapers } = useQuery({
    queryKey: ["papers", { collection_id: id }],
    queryFn: () => api.listPapers({ collection_id: id, page_size: 100 }),
    enabled: Boolean(id),
  });

  const removeMutation = useMutation({
    mutationFn: (paperId: string) => api.removePaperFromCollection(id!, paperId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["papers", { collection_id: id }] });
      queryClient.invalidateQueries({ queryKey: ["collections"] });
    },
  });

  const papers = papersData?.items ?? [];

  if (loadingCol) {
    return <div className="p-8 text-sm text-ink-2">正在加载课题…</div>;
  }

  if (!collection) {
    return (
      <div className="p-8 text-sm text-unsupported">
        未找到该课题。
        <Link to="/library" className="text-accent underline ml-2">
          返回文献库
        </Link>
      </div>
    );
  }

  return (
    <div className="min-h-full px-8 py-7 max-w-[1340px] mx-auto">
      <header className="flex flex-wrap items-start justify-between gap-4 mb-6">
        <div>
          <h1 className="text-[24px] font-semibold tracking-tight text-ink">{collection.name}</h1>
          {collection.description && (
            <p className="text-xs text-ink-2 mt-1">{collection.description}</p>
          )}
          <p className="text-xs text-ink-2 mt-1">共 {papers.length} 篇论文</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => navigate(`/chat?collection_id=${collection.id}`)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg saas-brand-gradient hover:brightness-105 text-white text-xs font-medium shadow-btn-primary transition-all"
          >
            <MessageSquareText className="w-3.5 h-3.5" />
            <span>{zhCN.collection.askInCollection}</span>
          </button>
        </div>
      </header>

      <div className="bg-sheet border border-rule/80 rounded-xl shadow-card overflow-hidden">
        {loadingPapers ? (
          <div className="p-6 text-xs text-ink-2">正在加载课题论文…</div>
        ) : papers.length === 0 ? (
          <div className="p-12 text-center text-sm text-ink-2">
            {zhCN.collection.emptyPapers}
          </div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-rule/80 bg-paper/70 text-xs text-ink-2">
                <th className="py-3 px-5 font-medium">标题</th>
                <th className="py-3 px-3 font-medium w-40">作者</th>
                <th className="py-3 px-3 font-medium w-16">年份</th>
                <th className="py-3 px-3 font-medium w-24">页数</th>
                <th className="py-3 px-5 w-20 text-right font-medium">移出</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule/60 text-sm">
              {papers.map((paper) => (
                <tr key={paper.id} className="group hover:bg-slate-50/90 transition-colors">
                  <td className="py-3.5 px-5">
                    <Link
                      to={`/papers/${paper.id}`}
                      className="font-medium text-ink group-hover:text-accent transition-colors"
                    >
                      {paper.title || paper.filename}
                    </Link>
                  </td>
                  <td className="py-3.5 px-3 text-xs text-ink-2">
                    {paper.authors?.length ? paper.authors.slice(0, 2).join(", ") : "—"}
                  </td>
                  <td className="py-3.5 px-3 text-xs text-ink-2 tabular-nums">
                    {paper.year ?? "—"}
                  </td>
                  <td className="py-3.5 px-3 text-xs text-ink-2 tabular-nums">
                    {paper.page_count} 页
                  </td>
                  <td className="py-3.5 px-5 text-right">
                    <button
                      type="button"
                      onClick={() => removeMutation.mutate(paper.id)}
                      className="p-1.5 rounded-md text-ink-2 hover:text-unsupported hover:bg-red-50 transition-colors"
                      title="移出本课题"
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
    </div>
  );
}
