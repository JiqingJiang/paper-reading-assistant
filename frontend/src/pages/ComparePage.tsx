import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCw } from "lucide-react";
import { api, type CompareTablePublic } from "@/api/client";

export function ComparePage() {
  const qc = useQueryClient();
  const [selectedPapers, setSelectedPapers] = useState<string[]>([]);
  const [title, setTitle] = useState("论文方法与实验对比表");
  const [activeTable, setActiveTable] = useState<CompareTablePublic | null>(null);

  const { data: papersData } = useQuery({
    queryKey: ["papers", { page_size: 100 }],
    queryFn: () => api.listPapers({ page_size: 100 }),
  });
  const { data: compares = [] } = useQuery({
    queryKey: ["compares"],
    queryFn: api.listCompares,
  });

  const createMutation = useMutation({
    mutationFn: () => api.createCompare({ title, paper_ids: selectedPapers }),
    onSuccess: (created) => {
      setActiveTable(created);
      qc.invalidateQueries({ queryKey: ["compares"] });
    },
  });

  const regenMutation = useMutation({
    mutationFn: ({ id, paperId, dim }: { id: string; paperId: string; dim: string }) =>
      api.regenerateCompareCell(id, { paper_id: paperId, dimension: dim }),
    onSuccess: (updated) => setActiveTable(updated),
  });

  const papers = papersData?.items ?? [];
  const paperTitleMap = new Map(papers.map((p) => [p.id, p.title || p.filename]));
  const current = activeTable ?? compares[0] ?? null;

  return (
    <div className="p-8 max-w-[1360px] mx-auto space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[20px] font-semibold text-ink">多篇论文对比表</h1>
          <p className="text-xs text-ink-2 mt-0.5">选择 2–10 篇论文，按研究问题、方法、数据集、指标、结果与局限自动提取</p>
        </div>
        {current && (
          <div className="flex items-center gap-2 text-xs">
            {(["md", "csv", "xlsx"] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() =>
                  api.downloadAuthedFile(`/compare/${current.id}/export?format=${fmt}`, `compare.${fmt}`)
                }
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-[6px] border border-rule bg-sheet hover:bg-paper"
              >
                <Download className="w-3.5 h-3.5" />
                <span>导出 {fmt.toUpperCase()}</span>
              </button>
            ))}
          </div>
        )}
      </header>

      <section className="p-4 rounded-[8px] border border-rule bg-sheet space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="px-3 py-1.5 border border-rule rounded-[6px] text-sm w-72"
            placeholder="对比表标题"
          />
          <button
            type="button"
            disabled={selectedPapers.length < 2 || createMutation.isPending}
            onClick={() => createMutation.mutate()}
            className="px-4 py-1.5 rounded-[6px] bg-accent text-white text-sm font-medium disabled:opacity-40"
          >
            {createMutation.isPending ? "正在提取各维度…" : `生成对比表（已选 ${selectedPapers.length} 篇）`}
          </button>
        </div>
        <div className="flex flex-wrap gap-2">
          {papers.map((p) => {
            const checked = selectedPapers.includes(p.id);
            return (
              <button
                key={p.id}
                type="button"
                onClick={() =>
                  setSelectedPapers((prev) =>
                    checked ? prev.filter((x) => x !== p.id) : [...prev, p.id].slice(0, 10)
                  )
                }
                className={`px-2.5 py-1 rounded-[6px] border text-xs ${
                  checked
                    ? "border-accent bg-[#e9f1ee] text-accent font-medium"
                    : "border-rule bg-paper/50 text-ink-2 hover:text-ink"
                }`}
              >
                {p.title || p.filename}
              </button>
            );
          })}
        </div>
      </section>

      {current && (
        <section className="bg-sheet border border-rule rounded-[8px] overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-rule bg-paper/60 text-ink-2">
                <th className="py-2.5 px-4 font-medium w-48">论文</th>
                {current.dimensions.map((d) => (
                  <th key={d} className="py-2.5 px-3 font-medium min-w-[160px]">
                    {d}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {current.paper_ids.map((pid) => (
                <tr key={pid} className="align-top">
                  <td className="py-3 px-4 font-medium text-ink">
                    {paperTitleMap.get(pid) || pid}
                  </td>
                  {current.dimensions.map((dim) => {
                    const cell = (current.cells as Record<string, { value?: string; status?: string }>)?.[`${pid}::${dim}`];
                    return (
                      <td key={dim} className="py-3 px-3 text-ink group relative">
                        <div className={cell?.value === "未提及" ? "text-ink-2" : "text-ink"}>
                          {cell?.value || "未提及"}
                        </div>
                        <button
                          type="button"
                          onClick={() => regenMutation.mutate({ id: current.id, paperId: pid, dim })}
                          title="重新提取该单元格"
                          className="opacity-0 group-hover:opacity-100 absolute top-2 right-2 p-1 text-ink-2 hover:text-accent"
                        >
                          <RotateCw className="w-3 h-3" />
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
