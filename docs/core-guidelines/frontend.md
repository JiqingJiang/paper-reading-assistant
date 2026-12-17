# 前端研发规范（`CG-F*`）

- **`CG-F1` 设计令牌统一**：所有配色、字体与高亮样式严格复用 `frontend/src/styles/tokens.css`（明亮学术阅读风、`Source Serif 4`、`#fef08a` 荧光笔高亮），不在组件内散落魔法色值。
- **`CG-F2` 克制的引用呈现与流式秒点跳转**：
  - `QaPanel.tsx` 收到 SSE `evidence` 事件中的初步 `citations` 即解锁点击跳页，收到最终 `citations` 后平滑替换；
  - `MarkdownWithCitations.tsx` 将相邻及空格分隔编号（`[1][2]`、`[1] [2]`、`[1, 2]`）合并去重为紧凑上标组，正则必须避开 Markdown 链接 `[1](url)`、引用定义 `[1]: url` 与引用式链接 `[text][1]`；
  - 正文行内角标统一为无边框、无彩色底块、无 `✓`/`~`/`!` 符号的纯色上标，核验详情与摘录收敛在悬停 Tooltip 与底部参考来源面板。
- **`CG-F3` 接口类型与构建门禁**：后端 API 响应契约变更时同步更新 `frontend/src/api/client.ts` 与 `schema.d.ts`；改动 `frontend/` 后必须通过 `typecheck`、`lint`、`test` 与 `build`。
