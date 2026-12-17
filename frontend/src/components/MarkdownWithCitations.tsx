import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { CitationItem, SentenceVerdictItem } from "@/api/client";
import { PaperAssetImage } from "@/components/PaperAssetImage";

interface Props {
  content: string;
  citations: CitationItem[];
  verdicts?: SentenceVerdictItem[];
  onLocateCitation: (citation: CitationItem) => void;
  compact?: boolean;
}

const REASONING_TAG_STYLES: Record<string, string> = {
  批判推演: "bg-[#fdf3e7] text-[#9a5b13] border-[#e6c396]",
  延伸假设: "bg-[#eef2fa] text-[#33528a] border-[#c2d0ea]",
  研究启发: "bg-accent-soft text-accent border-accent/35",
  通用知识: "bg-paper text-ink-2 border-rule",
};

export interface CitationBadgeMeta {
  label: string;
  symbol: string;
  chipClass: string;
  pillClass: string;
}

export function getCitationBadgeMeta(cit?: CitationItem): CitationBadgeMeta {
  if (!cit || cit.locate_status === "unlocated" || cit.match_level === "none") {
    return {
      label: "无法定位",
      symbol: "?",
      chipClass: "bg-slate-100 text-slate-600 border-slate-300",
      pillClass: "bg-slate-100 text-slate-600 border-slate-200",
    };
  }
  if (cit.verdict_label === "unsupported") {
    return {
      label: "未支持",
      symbol: "!",
      chipClass: "bg-red-50 text-unsupported border-unsupported/40",
      pillClass: "bg-red-50 text-unsupported border-red-200",
    };
  }
  if (cit.verdict_label === "partial") {
    return {
      label: "部分支持",
      symbol: "~",
      chipClass: "bg-amber-50 text-partial border-partial/40",
      pillClass: "bg-amber-50 text-partial border-amber-200",
    };
  }
  if (cit.verdict_label === "supported") {
    return {
      label: "支持",
      symbol: "✓",
      chipClass: "bg-emerald-50 text-emerald-700 border-emerald-300/80",
      pillClass: "bg-emerald-50 text-emerald-700 border-emerald-200",
    };
  }
  return {
    label: "待核验",
    symbol: "",
    chipClass: "bg-accent-soft text-accent border-accent/30",
    pillClass: "bg-accent-soft text-accent border-accent/25",
  };
}

/**
 * Convert inline citation markers like [1], [1][8], [1, 2] into grouped markdown links,
 * strip legacy non-numeric tool pseudo-tags, and convert reasoning tags like 〔批判推演〕
 * (skipping fenced/inline code and regular links).
 */
function injectCitationLinks(markdown: string): string {
  const segments = markdown.split(/(```[\s\S]*?```|`[^`\n]+`)/g);
  return segments
    .map((seg, idx) => {
      if (idx % 2 === 1) return seg; // inside code
      let next = seg.replace(/\s*\[(?:表格工具结果|安全计算结果|工具结果|计算结果)\]/g, "");
      next = next.replace(
        /(?<!\])\[\d+(?:\s*[,，、]\s*\d+)*\](?!\s*[:(])(?:[ \t]*\[\d+(?:\s*[,，、]\s*\d+)*\](?!\s*[:(]))*/g,
        (full: string) => {
        const seen = new Set<string>();
        const nums: string[] = [];
        for (const m of full.matchAll(/\d+/g)) {
          const n = m[0];
          if (!seen.has(n)) {
            seen.add(n);
            nums.push(n);
          }
        }
        if (nums.length === 0) return full;
        return `[${nums.join(",")}](#cite-group-${nums.join(",")})`;
      });
      next = next.replace(
        /〔(批判推演|延伸假设|研究启发|通用知识)〕/g,
        (_full, tag: string) => `[${tag}](#reasoning-${encodeURIComponent(tag)})`
      );
      return next;
    })
    .join("");
}

function allowPaperAssetUrl(url: string): string {
  if (
    url.startsWith("paper-asset://") ||
    url.startsWith("#cite-") ||
    url.startsWith("#reasoning-")
  ) {
    return url;
  }
  return defaultUrlTransform(url);
}

export function MarkdownWithCitations({
  content,
  citations,
  verdicts = [],
  onLocateCitation,
  compact = false,
}: Props) {
  const citMap = new Map(citations.map((c) => [c.id, c]));
  const hasUnsupported = verdicts.some((v) => v.label === "unsupported");
  const hasPartial = verdicts.some((v) => v.label === "partial");

  const fallbackChipClass = hasUnsupported
    ? "bg-red-50 text-unsupported border-unsupported/40"
    : hasPartial
      ? "bg-amber-50 text-partial border-partial/40"
      : "bg-accent-soft text-accent border-accent/30";

  const processed = injectCitationLinks(content);

  return (
    <div
      className={`reading-prose text-ink ${compact ? "text-[14px] leading-[1.7]" : "text-[15px] leading-[1.75]"}`}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={allowPaperAssetUrl}
        components={{
          h1: ({ children }) => (
            <h1 className="text-[17px] font-semibold text-ink mt-3 mb-1.5 font-sans">{children}</h1>
          ),
          h2: ({ children }) => (
            <h2 className="text-[15.5px] font-semibold text-ink mt-3 mb-1.5 font-sans">{children}</h2>
          ),
          h3: ({ children }) => (
            <h3 className="text-[14.5px] font-semibold text-ink mt-2.5 mb-1 font-sans">{children}</h3>
          ),
          p: ({ children }) => <p className="mb-2 last:mb-0">{children}</p>,
          ul: ({ children }) => <ul className="list-disc pl-5 mb-2 space-y-1">{children}</ul>,
          ol: ({ children }) => <ol className="list-decimal pl-5 mb-2 space-y-1">{children}</ol>,
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          strong: ({ children }) => <strong className="font-semibold text-ink">{children}</strong>,
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-accent/40 pl-3 my-2 text-ink-2 italic">
              {children}
            </blockquote>
          ),
          img: ({ src, alt }) => {
            if (src && src.startsWith("paper-asset://")) {
              const rest = src.slice("paper-asset://".length);
              const slashIdx = rest.indexOf("/");
              if (slashIdx > 0) {
                const paperId = rest.slice(0, slashIdx);
                const blockId = decodeURIComponent(rest.slice(slashIdx + 1));
                return (
                  <PaperAssetImage
                    paperId={paperId}
                    blockId={blockId}
                    alt={alt}
                    compact={compact}
                  />
                );
              }
            }
            return (
              <img
                src={src}
                alt={alt || ""}
                className="my-2 max-w-full rounded-[6px] border border-rule"
              />
            );
          },
          code: ({ className, children, ...props }) => {
            const isBlock = Boolean(className?.includes("language-"));
            if (isBlock) {
              return (
                <code
                  className="block p-2.5 my-2 rounded-[6px] bg-paper border border-rule text-xs font-mono overflow-x-auto"
                  {...props}
                >
                  {children}
                </code>
              );
            }
            return (
              <code
                className="px-1 py-0.5 rounded bg-paper border border-rule/70 text-[12.5px] font-mono"
                {...props}
              >
                {children}
              </code>
            );
          },
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto">
              <table className="w-full text-xs border-collapse border border-rule">{children}</table>
            </div>
          ),
          th: ({ children }) => (
            <th className="border border-rule bg-paper px-2.5 py-1.5 text-left font-medium text-ink">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="border border-rule px-2.5 py-1.5 text-ink">{children}</td>
          ),
          a: ({ href, children }) => {
            if (href && href.startsWith("#reasoning-")) {
              const tag = decodeURIComponent(href.slice("#reasoning-".length));
              const style = REASONING_TAG_STYLES[tag] || REASONING_TAG_STYLES["通用知识"];
              return (
                <span
                  className={`inline-flex items-center px-1.5 py-0.5 mr-1 rounded-[4px] border text-[11px] font-sans font-medium align-baseline ${style}`}
                >
                  {tag}
                </span>
              );
            }
            if (href && (href.startsWith("#cite-group-") || href.startsWith("#cite-"))) {
              const rawNums = href.startsWith("#cite-group-")
                ? href.slice("#cite-group-".length).split(",")
                : [href.slice("#cite-".length)];
              const nums = rawNums.map((n) => Number(n)).filter((n) => Number.isFinite(n) && n > 0);
              return (
                <span className="inline-flex items-baseline align-super text-[11px] leading-none mx-0.5 font-sans">
                  {nums.map((num, idx) => {
                    const cit = citMap.get(num);
                    const badge =
                      cit?.verdict_label || cit?.locate_status
                        ? getCitationBadgeMeta(cit)
                        : { label: "引用", symbol: "", chipClass: fallbackChipClass, pillClass: "" };
                    const confText =
                      cit && typeof cit.confidence === "number" && cit.confidence > 0
                        ? ` · 置信度 ${Math.round(cit.confidence * 100)}%`
                        : "";
                    const quotePreview = cit?.aligned_quote || cit?.snippet || "";
                    const titleText = cit
                      ? `[${num}] ${badge.label}${confText} · ${cit.paper_short} · 第 ${(cit.page_start ?? 0) + 1} 页\n${quotePreview}`
                      : `引用 ${num}`;
                    return (
                      <span key={num} className="inline-flex items-baseline">
                        {idx > 0 && <span className="text-ink-3/60 select-none">,</span>}
                        <button
                          type="button"
                          disabled={!cit}
                          onClick={(e) => {
                            e.preventDefault();
                            if (cit) onLocateCitation(cit);
                          }}
                          title={titleText}
                          className="inline-flex items-center justify-center px-1 py-0.5 rounded-[3px] text-ink-3 hover:text-accent hover:bg-accent-soft font-medium cursor-pointer transition-colors disabled:opacity-45 disabled:cursor-default"
                        >
                          <span>{num}</span>
                        </button>
                      </span>
                    );
                  })}
                </span>
              );
            }
            return (
              <a
                href={href}
                target="_blank"
                rel="noreferrer"
                className="text-accent underline hover:opacity-80"
              >
                {children}
              </a>
            );
          },
        }}
      >
        {processed}
      </ReactMarkdown>
    </div>
  );
}
