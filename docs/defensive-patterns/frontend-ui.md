# 前端渲染与流式交互防御性模式

## 流式正文不会被后置清洗覆盖

`QaPanel.tsx` 通过拼接 `event: token` 实时渲染正文，流结束后不会用后端 `postprocess.py` 的 `cleaned_answer` 覆盖页面上已展示的文本。因此对于伪工具标签（如 `[表格工具结果]`）或冗余引用，必须从 Prompt 与工具输出格式源头根治，前端正则与后端清洗仅作为历史数据兜底。

## 行内引用正则必须避开合法 Markdown 语法

处理行内 `[n]` 或 `[1, 2]` 合并分组时，先跳过围栏代码块与行内代码，再用负向断言避开普通链接 `[1](url)`、引用定义 `[1]: url` 与引用式链接 `[text][1]`，同时用 `[ \t]*`（而非 `\s*`）连接空格分隔的相邻角标 `[1] [2]`，防止跨行误合并。详见 [20261218-citation-density-and-tool-tag-leak.md](../../.agents/notes/20261218-citation-density-and-tool-tag-leak.md)。
