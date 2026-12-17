# Agent Note: 引用编号过密、工具伪引用泄漏与流式跳转延迟治理

Status: implemented
Date: 2026-12-18
Issue: [#2](https://github.com/JiqingJiang/paper-reading-assistant/issues/2)

## 问题

普通提问与方法论精读模式下，回答正文普遍存在四个互相咬合的体验与正确性缺陷：其一，`answer_system.v1.md`、`methodology_service.py` 的 `build_methodology_instruction` 与内置方法论 `system_hint` 三重叠加强制“每句事实后必标 `[n]`”，迫使模型在每句甚至每个分句末尾重复贴标；其二，后端 `postprocess.py` 与 `verifier.py` 将核验粒度锁死在单句孤立级别，且只识别单个 `\[(\d+)\]`，不识别 `[1, 2]` 合并格式，一旦减少标注或合并标注即判 `uncited`；其三，`agent/graph.py` 将 `table_query` 与 `python_calc` 的结果以 `[表格工具结果]`、`[安全计算结果]` 方括号前缀直接拼进 `<EVIDENCE>`，模型误将其当作引用编号抄入正文，而前后端只解析纯数字编号，导致不可点击的伪标签原样裸露；其四，前端把所有行内角标渲染为带边框底色与 `✓`/`~`/`!` 符号的高噪音胶囊，且流式输出期间要等待后置 LLM Judge 核验完成才收到 `citations` 坐标，导致点击引用在生成后十余秒内无响应。

## 决策

工具辅助数据与可引用证据在结构上彻底隔离。`agent/graph.py` 移除 `[表格工具结果]` 与 `[安全计算结果]` 方括号前缀，改为清晰的纯中文辅助说明；`chat_service.py` 与 `evals/runner.py` 将 `extra_observations` 移出 `<EVIDENCE>`，置于独立的 `<TOOL_AUXILIARY_DATA>` 块中，明确声明仅作数值核对且禁止作为引用编号。`postprocess.py` 与前端 `MarkdownWithCitations.tsx` 同时增加兜底正则，清理历史数据或弱模型偶然输出的伪工具标签。

提示词单点收口并大幅降低标注密度。新增 `backend/app/prompts/answer_system.v2.md`（替代 `v1` 为默认回答提示词），删除 `methodology_service.py` 中 7 个内置方法论与指令构造器里的重复强制逐句标注话术，明确改为“极度克制的锚点式标注”：不要每句、每条要点或每段都挂 `[n]`，仅在具体实验数值/超参、明确图/表/公式位置及核心原话结论处少量标注，常规概括、大白话直觉与过渡总结不挂编号。

后端解析与核验同步升级至块级继承与多编号契约对齐。`AnswerSentence` 新增 `block_idx`，`postprocess.py` 按 Markdown 段落/列表项分配 `block_idx`，并将引用正则统一升级为 `_CIT_GROUP_RE`（支持 `[1, 2]`、`[1，2]`、`[1、2]`，同时精确剔除组内越界单号如 `[1, 99]`）。`verifier.py` 抽取 `_build_block_citations` 供 `verify_sentences` 与 `aggregate_citation_verdicts` 共用：同一块内未单标的前置事实句继承该块引用集合并照常执行真实核验（不免检），且继承句若被判 `unsupported`，会在聚合阶段按保守最严优先级正确上报到对应引用，避免幻觉被吞掉。

前端实现秒级可点与极简纯色上标降噪。`chat_service.py` 在保持 `specs/05 §6` SSE 事件顺序（`evidence < token < citations < verification`）的前提下，于 `evidence` 事件中随附带页码与框坐标的初步 `citations`；`QaPanel.tsx` 收到即解锁跳转，流式边输出即可点击定位 PDF，核验完成后再由 `citations` 事件平滑覆盖为带精确定位引语与核验状态的最终数据。`MarkdownWithCitations.tsx` 将相邻或空格分隔的编号（如 `[1] [2]`、`[1, 2]`）合并去重为紧凑上标组（同时避开 Markdown 链接 `[1](url)`、引用定义 `[1]: url` 与引用式链接 `[text][1]`），正文所有行内角标统一为无边框、无彩色底块、无 `✓`/`~`/`!` 符号的纯色小上标，完整核验状态与原文摘录收敛至悬停 Tooltip 与底部参考来源列表。

## 备选方案

**仅在 `postprocess.py` 中清洗伪标签和折叠重复 `[n]`。** 不予采用，因为 `QaPanel.tsx` 实时拼接 `token` 流，流结束后不会用后端 `cleaned_answer` 覆盖页面正文；不从工具输入格式与提示词源头治理，用户当场看到的仍是脏文本，刷新后才变干净。

**在流式开始前提前发送独立的 `event: citations`。** 不予采用，因为这会破坏 `specs/05 §6` 约定的 SSE 事件顺序并导致 `test_m3_end_to_end_sse_qa_cross_lingual_and_refusal` 集成契约断言失败；将初步坐标随附在 `evidence` 事件中既满足协议顺序，又实现零等待点击跳转。

**在正文行内对 `partial` / `unsupported` 角标保留红黄色块与 `~`/`!` 符号。** 不予采用，因为长文精读中的概括性总结句在 LLM Judge 下容易触发 `partial`，正文里大量红黄橙色块与波浪线感叹号会严重干扰阅读；核验结论收敛到 Tooltip 与参考来源面板更符合克制的学术阅读体验。

**同块继承引用时直接跳过前置句核验并标记 `supported`。** 不予采用，因为这会放过“前半句编造、后半句挂真实引用”的幻觉；继承引用后照常送检并在聚合阶段保留最严 verdict，才能兼顾阅读清爽与核验严谨。

## 影响

流式回答期间点击任意已出现的 `[n]` 即可立即跳转至 PDF 对应页面和文本块，不再等待后置核验结束；核验完成后引用高亮会自动细化至短引语 span。正文视觉噪音显著降低，不再出现 `[表格工具结果]` 或红黄绿符号干扰，用户仍可通过悬停或展开底部参考来源查看每条引用的核验结论与置信度。后端 63 项单测、前端 3 个测试文件（含新增 `MarkdownWithCitations.test.tsx`）、TypeScript/ESLint 与生产构建全部通过。

## 改动范围

- `backend/app/prompts/answer_system.v2.md`（新建）：v2 极简锚点式引用系统提示词。
- `backend/app/services/methodology_service.py`：清理内置方法论与指令构造器中的重复逐句贴标指令。
- `backend/app/agent/graph.py`：移除 `[表格工具结果]` / `[安全计算结果]` 方括号前缀。
- `backend/app/services/chat_service.py`、`backend/app/evals/runner.py`：切换至 `answer_system.v2`；将工具输出隔离至 `<TOOL_AUXILIARY_DATA>`；`evidence` 事件随附初步 `citations` 实现流式秒点跳转。
- `backend/app/domain/citation.py`：`AnswerSentence` 新增 `block_idx: int = 0`。
- `backend/app/answering/postprocess.py`：新增 `split_sentences_with_blocks()`、多编号方括号解析与越界清洗、伪工具标签兜底清洗。
- `backend/app/answering/verifier.py`：共享 `_build_block_citations()`，实现核验与聚合双端块级引用继承及模板缺失兜底。
- `frontend/src/components/QaPanel.tsx`：收到 `evidence` 事件即加载初步 `citations` 解锁跳转。
- `frontend/src/components/MarkdownWithCitations.tsx`：合并相邻/空格分隔角标、避开 Markdown 链接与引用定义、统一极简纯色无符号上标、过滤历史伪工具标签。
- `specs/05-answering-and-citation.md`、`docs/rag-and-agent.md`、`docs/README.md`：同步 SDD 规格与文档中心导航。
- `backend/tests/unit/test_issue_fixes.py`、`frontend/src/components/__tests__/MarkdownWithCitations.test.tsx`：补充前后端完整回归单测。
