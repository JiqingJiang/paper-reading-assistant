import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CitationItem } from "@/api/client";
import { MarkdownWithCitations } from "@/components/MarkdownWithCitations";

function makeCit(id: number, verdict: CitationItem["verdict_label"]): CitationItem {
  return {
    id,
    chunk_id: `p1:c${id}`,
    paper_id: "p1",
    paper_short: "Vaswani2017",
    kind: "text",
    section_path: ["3 Model"],
    page_start: id - 1,
    snippet: `Snippet ${id}`,
    highlights: [],
    match_level: "exact",
    locate_status: "located",
    verdict_label: verdict,
    confidence: 0.92,
    aligned_quote: `Quote ${id}`,
  };
}

describe("MarkdownWithCitations", () => {
  it("groups consecutive/spaced citations, strips pseudo tool tags, and preserves markdown links", () => {
    const onLocate = vi.fn();
    const citations = [makeCit(1, "supported"), makeCit(2, "unsupported")];
    const content = [
      "Transformer achieves 28.4 BLEU [1] [2][表格工具结果].",
      "See [1](https://example.com) for details [1, 2][安全计算结果].",
    ].join("\n\n");

    const { container } = render(
      <MarkdownWithCitations content={content} citations={citations} onLocateCitation={onLocate} />
    );

    expect(container.textContent).not.toContain("表格工具结果");
    expect(container.textContent).not.toContain("安全计算结果");

    // Regular markdown link [1](https://example.com) must remain an <a> tag
    const link = screen.getByRole("link", { name: "1" });
    expect(link).toHaveAttribute("href", "https://example.com");

    // Inline superscripts stay monochrome & symbol-free; verification details stay in title tooltip
    const buttons = screen.getAllByRole("button");
    const btn1 = buttons.find((b) => b.textContent === "1");
    const btn2 = buttons.find((b) => b.textContent === "2");
    expect(btn1).toBeDefined();
    expect(btn2).toBeDefined();
    expect(btn2?.getAttribute("title")).toContain("未支持");
    expect(container.textContent).not.toContain("✓");
    expect(container.textContent).not.toContain("!");
    expect(container.textContent).not.toContain("~");

    fireEvent.click(btn2!);
    expect(onLocate).toHaveBeenCalledWith(citations[1]);
  });
});
