import { Image, Table2 } from "lucide-react";
import type { CitationItem } from "@/api/client";
import { PaperAssetImage } from "@/components/PaperAssetImage";

interface Props {
  citations: CitationItem[];
  onLocateCitation: (citation: CitationItem) => void;
}

/**
 * Append embedded `paper-asset://` markdown image links for any cited figures/tables
 * when saving an AI reply into a bidirectional note.
 */
export function appendMediaMarkdownForNote(
  content: string,
  citations: CitationItem[]
): string {
  const mediaCits = citations.filter(
    (c) => (c.kind === "figure" || c.kind === "table") && Boolean(c.asset_block_id)
  );
  if (mediaCits.length === 0) return content;

  const additions: string[] = [];
  const seen = new Set<string>();
  for (const c of mediaCits) {
    const uri = `paper-asset://${c.paper_id}/${c.asset_block_id}`;
    if (seen.has(uri) || content.includes(uri)) continue;
    seen.add(uri);
    const kindLabel = c.kind === "figure" ? "图" : "表";
    const pageNo = (c.page_start ?? 0) + 1;
    const alt = `[${c.id}] ${kindLabel} · ${c.paper_short} · 第 ${pageNo} 页`;
    additions.push(`![${alt}](${uri})`);
  }
  if (additions.length === 0) return content;
  return `${content.trim()}\n\n### 引用的论文图表\n\n${additions.join("\n\n")}`;
}

/**
 * Merge selected chat messages (and optionally existing note content/citations)
 * into a single Markdown body + renumbered citations array without `[n]` collisions.
 */
export function mergeChatItemsIntoNote(
  items: Array<{ role: "user" | "assistant"; content: string; citations: CitationItem[] }>,
  existing?: { content_md: string; citations: CitationItem[] }
): { content_md: string; citations: CitationItem[] } {
  const mergedCitations: CitationItem[] = existing ? [...existing.citations] : [];
  let nextId = mergedCitations.reduce((max, c) => Math.max(max, c.id), 0) + 1;

  const blocks: string[] = [];
  if (existing && existing.content_md.trim()) {
    blocks.push(existing.content_md.trim());
  }

  for (const item of items) {
    if (!item.content.trim()) continue;
    if (item.role === "user") {
      blocks.push(`**问：** ${item.content.trim()}`);
      continue;
    }
    const idMap = new Map<number, number>();
    const remappedCits: CitationItem[] = [];
    for (const c of item.citations) {
      const assigned = nextId++;
      idMap.set(c.id, assigned);
      const cloned: CitationItem = { ...c, id: assigned };
      mergedCitations.push(cloned);
      remappedCits.push(cloned);
    }
    const remappedText =
      idMap.size > 0
        ? item.content.replace(/\[(\d+)\](?!\()/g, (full, rawNum: string) => {
            const mapped = idMap.get(Number(rawNum));
            return mapped ? `[${mapped}]` : full;
          })
        : item.content;
    blocks.push(appendMediaMarkdownForNote(remappedText.trim(), remappedCits));
  }

  return {
    content_md: blocks.join("\n\n---\n\n"),
    citations: mergedCitations,
  };
}

export function CitationMediaStrip({ citations, onLocateCitation }: Props) {
  const mediaCits = citations.filter(
    (c) => (c.kind === "figure" || c.kind === "table") && Boolean(c.asset_block_id)
  );
  if (mediaCits.length === 0) return null;

  return (
    <div className="pt-2 space-y-2">
      <div className="text-[11px] font-medium text-ink-2">引用的原文图表（点击图片可放大）</div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        {mediaCits.map((c) => (
          <div
            key={`${c.id}-${c.asset_block_id}`}
            className="rounded-[7px] border border-rule bg-paper/50 p-2 space-y-1.5"
          >
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <span className="inline-flex items-center gap-1 font-medium text-accent truncate">
                {c.kind === "figure" ? (
                  <Image className="w-3 h-3 shrink-0" />
                ) : (
                  <Table2 className="w-3 h-3 shrink-0" />
                )}
                <span className="truncate">
                  [{c.id}] {c.kind === "figure" ? "原图" : "原表"} · 第 {(c.page_start ?? 0) + 1} 页
                </span>
              </span>
              <button
                type="button"
                onClick={() => onLocateCitation(c)}
                className="text-accent hover:underline shrink-0"
              >
                定位原文
              </button>
            </div>
            {c.asset_block_id && (
              <PaperAssetImage
                paperId={c.paper_id}
                blockId={c.asset_block_id}
                alt={c.snippet.slice(0, 80)}
                compact
              />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
