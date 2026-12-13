import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquareText, Table2, FileText, Trash2 } from "lucide-react";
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
    <div className="min-h-full px-8 py-6 max-w-[1320px] mx-auto">
      <header className="flex flex-wrap items-start justify-between gap-4 mb-6">
        <div>
          <h1 className="text-[20px] font-semibold text-ink">{collection.name}</h1>
          {collection.description && (
            <p className="text-xs text-ink-2 mt-1">{collection.description}</p>
          )}
          <p className="text-xs text-ink-2 mt-1">共 {papers.length} 篇论文</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => navigate(`/chat?collection_id=${collection.id}`)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] bg-accent hover:bg-[#1c463b] text-white text-xs font-medium"
          >
            <MessageSquareText className="w-3.5 h-3.5" />
            <span>{zhCN.collection.askInCollection}</span>
          </button>
          <button
            type="button"
            onClick={() => navigate(`/compare?collection_id=${collection.id}`)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] border border-rule bg-sheet hover:bg-paper text-xs text-ink"
          >
            <Table2 className="w-3.5 h-3.5" />
            <span>{zhCN.collection.createCompare}</span>
          </button>
          <button
            type="button"
            onClick={() => navigate(`/reviews?collection_id=${collection.id}`)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[6px] border border-rule bg-sheet hover:bg-paper text-xs text-ink"
          >
            <FileText className="w-3.5 h-3.5" />
            <span>{zhCN.collection.createReview}</span>
          </button>
        </div>
      </header>

      <div className="bg-sheet border border-rule rounded-[8px] overflow-hidden">
        {loadingPapers ? (
          <div className="p-6 text-xs text-ink-2">正在加载课题论文…</div>
        ) : papers.length === 0 ? (
          <div className="p-12 text-center text-sm text-ink-2">
            {zhCN.collection.emptyPapers}
          </div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-rule bg-paper/60 text-xs text-ink-2">
                <th className="py-2.5 px-4 font-medium">标题</th>
                <th className="py-2.5 px-3 font-medium w-40">作者</th>
                <th className="py-2.5 px-3 font-medium w-16">年份</th>
                <th className="py-2.5 px-3 font-medium w-24">页数</th>
                <th className="py-2.5 px-4 w-20 text-right font-medium">移出</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule text-sm">
              {papers.map((paper) => (
                <tr key={paper.id} className="hover:bg-paper/50">
                  <td className="py-3 px-4">
                    <Link
                      to={`/papers/${paper.id}`}
                      className="font-medium text-ink hover:text-accent"
                    >
                      {paper.title || paper.filename}
                    </Link>
                  </td>
                  <td className="py-3 px-3 text-xs text-ink-2">
                    {paper.authors?.length ? paper.authors.slice(0, 2).join(", ") : "—"}
                  </td>
                  <td className="py-3 px-3 text-xs text-ink-2">{paper.year ?? "—"}</td>
                  <td className="py-3 px-3 text-xs text-ink-2">{paper.page_count} 页</td>
                  <td className="py-3 px-4 text-right">
                    <button
                      type="button"
                      onClick={() => removeMutation.mutate(paper.id)}
                      className="p-1 text-ink-2 hover:text-unsupported"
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
