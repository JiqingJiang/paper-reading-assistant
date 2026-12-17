---
name: help
disable-model-invocation: true
description: ONLY invoke when the user explicitly runs /help (or $help). Do NOT trigger automatically from natural language. Explains PaperLens's lightweight SDD development workflow and the 6 manual slash commands.
---

# PaperLens 极简 SDD 研发向导（`/help`）

当用户显式输入 `/help` 时，用简洁平实的中文直接向用户输出以下指南（不自动改动任何代码或文档）：

## 1. 平时怎么开发？（零心智负担）

**直接像平时聊天一样在窗口提需求或报 Bug 即可，不需要记任何前置命令。**

- 新开会话时，AI 会自动通过 [AGENTS.md](../../../AGENTS.md) 路由表**按需只读相关的 1～2 份 `docs/` 规格文档**与 [`.agents/notes/`](../../notes/README.md) 经验标题，**不会全量扫代码耗 Token**。
- 在开发和调 Bug 期间，AI 默认遵守**三条铁律**：
  1. **不乱写/改文档**：任务没跑通、你没确认效果前，AI 只改代码和测试，绝不新建计划文件，绝不中途反复改 `docs/` 或 `.agents/notes/`；
  2. **不误触 Skill**：所有项目 Skill 仅在你敲 `/命令` 时执行；
  3. **不擅自 Commit**：改完代码并跑通最小测试后留在工作区等你体验确认。

## 2. 按需手动调用的 6 个原子命令

平时聊天够用就不敲；需要精细控制某个环节时，敲对应短命令即可：

| 命令 | 做什么 | 什么时候敲 |
|---|---|---|
| `/help` | 查看本页研发流程与命令速查 | 忘了命令或新会话上手时 |
| `/spec` | 读 `docs/` 活规格，在对话里给出改动规格与实现方案（**默认不落盘建文件**） | 做跨模块新功能、想先对齐设计再写代码时 |
| `/debug` | 先查清真根因与证据，再做最小修复（禁止瞎猜硬改） | 遇到顽固或反复修不好的复杂 Bug 时 |
| `/review` | 对**当前工作区未提交的改动**做独立 Code Review 并核对测试门禁 | 代码写完、准备收口前想查漏补缺时 |
| `/sync` | **一键知识沉淀**：将定型后的契约变更同步回 `docs/` 活规格，并按需把踩坑经验记入 `.agents/notes/` | **你本地体验确认功能没问题后**，想让文档与代码保持同步、留住本次会话经验时 |
| `/commit` | 检查隐私红线与文档门禁，按中文 Conventional Commits 干净提交 | 确认收口、准备提交代码时 |

## 3. 典型使用节奏

- **日常小改 / 小修**：直接聊天让 AI 改代码 → 你体验没问题 → 敲 `/commit`（若改了接口/踩了大坑，先敲 `/sync` 再 `/commit`）。
- **较大特性（完整 SDD 闭环）**：`/spec` 对齐方案 → 让 AI 写代码（遇卡点可 `/debug`）→ 你体验通过 → `/review` → `/sync` → `/commit`。
