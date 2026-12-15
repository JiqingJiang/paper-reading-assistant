import { useState } from "react";
import katex from "katex";
import { BookmarkPlus, Check, Lightbulb, MessageSquarePlus } from "lucide-react";
import { api, type ParsedBlock, type ParsedDocument } from "@/api/client";
import { PaperAssetImage } from "@/components/PaperAssetImage";

function EquationView({ latex }: { latex: string }) {
  const cleaned = latex.replace(/^\$\$|\$\$$/g, "").trim();
  try {
    const html = katex.renderToString(cleaned, {
      displayMode: true,
      throwOnError: false,
    });
    return <div className="my-2 overflow-x-auto" dangerouslySetInnerHTML={{ __html: html }} />;
  } catch {
    return <pre className="text-xs bg-paper p-2 rounded overflow-x-auto">{latex}</pre>;
  }
}

interface Props {
  paperId: string;
  paperTitle?: string;
  parsed: ParsedDocument;
  activeBlockId: string | null;
  onLocateBlock: (block: ParsedBlock) => void;
  onExplainBlock?: (block: ParsedBlock) => void;
  onCiteBlock?: (block: ParsedBlock) => void;
}

export function ParsedPanel({
  paperId,
  paperTitle,
  parsed,
  activeBlockId,
  onLocateBlock,
  onExplainBlock,
  onCiteBlock,
}: Props) {
  const [savedBlockIds, setSavedBlockIds] = useState<Record<string, boolean>>({});

  const activeBlocks = (parsed.blocks ?? [])
    .filter((b) => b.order >= 0)
    .sort((a, b) => a.order - b.order);
  const quality = parsed.quality ?? {
    score: 100,
    pages: parsed.pages?.length ?? 0,
    ocr_pages: 0,
    garbled_ratio: 0,
    warnings: [],
  };
  const warnings = quality.warnings ?? [];
  const score = quality.score ?? 100;
  const garbledRatio = quality.garbled_ratio ?? 0;

  const handleSaveBlockToNote = async (blk: ParsedBlock) => {
    if (savedBlockIds[blk.id]) return;
    const pageNo = (blk.spans[0]?.page ?? 0) + 1;
    const isFig = blk.type === "figure";
    const kindLabel = isFig ? "原图" : "原表";
    const caption = (blk.text || "").trim();
    const uri = `paper-asset://${paperId}/${blk.id}`;
    const mdLines = [
      `### ${kindLabel}摘录（${paperTitle || "当前论文"} · 第 ${pageNo} 页）[1]`,
      "",
      `![${kindLabel} · 第 ${pageNo} 页](${uri})`,
    ];
    if (caption && caption !== "[Figure]") {
      mdLines.push("", caption);
    }
    await api.createNote({
      paper_id: paperId,
      source_type: "highlight",
      content_md: mdLines.join("\n"),
      source_ref: {
        citations: [
          {
            id: 1,
            chunk_id: blk.id,
            paper_id: paperId,
            paper_short: (paperTitle || "当前论文").slice(0, 40),
            kind: isFig ? "figure" : "table",
            asset_block_id: blk.id,
            page_start: blk.spans[0]?.page ?? 0,
            snippet: caption.slice(0, 240) || `${kindLabel}（第 ${pageNo} 页）`,
            highlights: blk.spans,
            match_level: "block",
          },
        ],
      },
      tags: [isFig ? "论文配图" : "论文表格"],
    });
    setSavedBlockIds((prev) => ({ ...prev, [blk.id]: true }));
  };

  return (
    <div className="p-4 space-y-4">
      {/* Quality summary */}
      <div className="p-3 rounded-[8px] border border-rule bg-paper/60 text-xs space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="font-medium text-ink">解析质量自检</span>
          <span
            className={
              score < 60
                ? "text-partial font-semibold"
                : "text-accent font-semibold"
            }
          >
            {Math.round(score)} / 100
          </span>
        </div>
        <div className="text-ink-2 flex flex-wrap gap-x-3 gap-y-0.5">
          <span>解析器：{parsed.parser}</span>
          <span>页数：{quality.pages ?? 0}</span>
          <span>OCR 页：{quality.ocr_pages ?? 0}</span>
          <span>乱码率：{(garbledRatio * 100).toFixed(2)}%</span>
        </div>
        {warnings.length > 0 && (
          <ul className="list-disc pl-4 text-partial space-y-0.5">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        )}
      </div>

      {/* Structured blocks */}
      <div className="space-y-2.5">
        {activeBlocks.map((blk) => {
          const isSelected = blk.id === activeBlockId;
          const pageNo = (blk.spans[0]?.page ?? 0) + 1;
          const isMediaBlock = blk.type === "figure" || blk.type === "table";
          return (
            <div
              key={blk.id}
              onClick={() => onLocateBlock(blk)}
              className={`p-3 rounded-[6px] border cursor-pointer transition-colors ${
                isSelected
                  ? "border-accent bg-accent-soft/50"
                  : "border-rule bg-sheet hover:border-accent/50"
              }`}
            >
              <div className="flex items-center justify-between text-[11px] text-ink-2 mb-1.5 gap-2 flex-wrap">
                <span>
                  #{blk.order} · {blk.type}
                </span>
                <div className="flex items-center gap-1.5 flex-wrap">
                  {isMediaBlock && onCiteBlock && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onCiteBlock(blk);
                      }}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[4px] border border-accent/25 bg-accent-soft/70 text-accent hover:bg-accent-soft font-medium"
                      title="引用该图/表向 AI 提问"
                    >
                      <MessageSquarePlus className="w-3 h-3" />
                      <span>引用提问</span>
                    </button>
                  )}
                  {isMediaBlock && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleSaveBlockToNote(blk);
                      }}
                      disabled={savedBlockIds[blk.id]}
                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[4px] border font-medium ${
                        savedBlockIds[blk.id]
                          ? "border-accent/30 bg-accent-soft text-accent"
                          : "border-rule bg-paper/60 text-ink-2 hover:text-accent hover:border-accent/30"
                      }`}
                      title="将该图/表连同 PDF 页码锚点存为笔记"
                    >
                      {savedBlockIds[blk.id] ? (
                        <Check className="w-3 h-3" />
                      ) : (
                        <BookmarkPlus className="w-3 h-3" />
                      )}
                      <span>{savedBlockIds[blk.id] ? "已存笔记" : "存笔记"}</span>
                    </button>
                  )}
                  {!isMediaBlock && onExplainBlock && (blk.text || blk.latex) && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onExplainBlock(blk);
                      }}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[4px] border border-accent/25 bg-accent-soft/70 text-accent hover:bg-accent-soft font-medium"
                      title="按 5 步讲人话方法论拆解该块内容"
                    >
                      <Lightbulb className="w-3 h-3" />
                      <span>5步讲人话</span>
                    </button>
                  )}
                  <span>第 {pageNo} 页</span>
                </div>
              </div>

              {blk.type === "figure" ? (
                <div onClick={(e) => e.stopPropagation()}>
                  <PaperAssetImage
                    paperId={paperId}
                    blockId={blk.id}
                    alt={blk.text && blk.text !== "[Figure]" ? blk.text : `第 ${pageNo} 页配图`}
                    compact
                  />
                </div>
              ) : blk.type === "table" && blk.table_html ? (
                <div
                  className="overflow-x-auto text-xs [&_table]:w-full [&_table]:border-collapse [&_th]:border [&_th]:border-rule [&_th]:bg-paper [&_th]:px-2 [&_th]:py-1 [&_td]:border [&_td]:border-rule [&_td]:px-2 [&_td]:py-1"
                  dangerouslySetInnerHTML={{ __html: blk.table_html }}
                />
              ) : blk.type === "table" ? (
                <div onClick={(e) => e.stopPropagation()} className="space-y-1.5">
                  <PaperAssetImage
                    paperId={paperId}
                    blockId={blk.id}
                    alt={`第 ${pageNo} 页表格`}
                    compact
                  />
                  {blk.text && (
                    <p className="text-xs text-ink-2 leading-relaxed whitespace-pre-wrap line-clamp-4">
                      {blk.text}
                    </p>
                  )}
                </div>
              ) : blk.type === "equation" && blk.latex ? (
                <EquationView latex={blk.latex} />
              ) : blk.type === "heading" || blk.type === "title" ? (
                <div className="font-semibold text-ink text-sm">{blk.text}</div>
              ) : (
                <p className="text-xs text-ink leading-relaxed whitespace-pre-wrap">{blk.text}</p>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
