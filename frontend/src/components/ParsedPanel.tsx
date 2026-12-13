import katex from "katex";
import type { ParsedBlock, ParsedDocument } from "@/api/client";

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
  parsed: ParsedDocument;
  activeBlockId: string | null;
  onLocateBlock: (block: ParsedBlock) => void;
}

export function ParsedPanel({ parsed, activeBlockId, onLocateBlock }: Props) {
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
          return (
            <div
              key={blk.id}
              onClick={() => onLocateBlock(blk)}
              className={`p-3 rounded-[6px] border cursor-pointer transition-colors ${
                isSelected
                  ? "border-accent bg-[#e9f1ee]/50"
                  : "border-rule bg-sheet hover:border-accent/50"
              }`}
            >
              <div className="flex items-center justify-between text-[11px] text-ink-2 mb-1">
                <span>
                  #{blk.order} · {blk.type}
                </span>
                <span>第 {pageNo} 页</span>
              </div>

              {blk.type === "table" && blk.table_html ? (
                <div
                  className="overflow-x-auto text-xs [&_table]:w-full [&_table]:border-collapse [&_th]:border [&_th]:border-rule [&_th]:bg-paper [&_th]:px-2 [&_th]:py-1 [&_td]:border [&_td]:border-rule [&_td]:px-2 [&_td]:py-1"
                  dangerouslySetInnerHTML={{ __html: blk.table_html }}
                />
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
