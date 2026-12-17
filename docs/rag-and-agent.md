# 解析、检索与 Agent 引擎详解

本文档梳理从 PDF 上传解析、结构化索引、混合检索优化、LangGraph 多步推理到句子级引用核验的完整核心链路。

## 1. 复杂 PDF 解析与结构化切块

### 1.1 解析与后处理流水线
- 解析器位于 `backend/app/adapters/parsers/`，支持 MinerU（本地/云）与 **PyMuPDF v3.0 第一性原理版面引擎（`layout_engine.py`）** 双适配，输出统一的 `ParsedDocument`（含每页 `Block` 类型、阅读顺序、坐标 `bbox`、图片切片路径、表格二维网格与双语元数据）。
- PyMuPDF v3.0 版面引擎分 5 步直接从 PDF 底层原语重建结构：① 文档级正文字号标定、1D X 轴投影中缝分栏建模与原生 PDF 书签提取；② 原子 `span` 级视觉行重建与页眉过滤；③ 分栏安全 `find_tables()` 校验 + 栏域受限三线表（booktabs）横线检测；④ 图注锚定的矢量/位图连通视觉分量框图；⑤ 书签精确绑定与严格左栏→右栏阅读顺序组装。
- 后处理流水线（`backend/app/parsing/postprocess.py`）覆盖坐标归一化、页眉页脚剔除、断词连字符与跨页段落合并、章节层级树重建、表格合并单元格展开及文档解析质量打分；前端对 v3.0 解析结果采用单一数据源渲染，并在阅读器左侧「解析自检」卡片提供一键重解析升级。

### 1.2 结构感知切块与参考文献入库
切块逻辑位于 `backend/app/indexing/chunker.py`：
1. **正文不跨章节**：同一 `section_path` 内累积段落、列表与代码块（目标 450 token，上限 800 token），超限时按中英文句边界切分；行间公式并入前一段落。
2. **摘要、表格、配图独立成块**：摘要单独成块（`abstract`）；表格保留表注 + Markdown 表格 + 表脚注（`table`）；图片保留图注 + 机器描述 + 切片图路径（`figure`）。
3. **参考文献分块入库**：在正文块之后，将 `BlockType.REFERENCE_ITEM` 条目按 ≤320 token 打包为独立 `section_path=["References"]` 分块纳入混合检索索引，解决“结合正文与参考文献核对前人工作”类多片段题的漏召回问题。
4. **上下文标题增强（Contextual Chunk Header）**：向量化文本自动拼接 `论文短标题 | 章节路径`，缓解论文中大量“我们的方法/该模型”代词导致的语义漂移。

## 2. 混合检索与性能优化

检索流水线位于 `backend/app/retrieval/pipeline.py`，围绕 **高召回 + 低延迟** 做了四项关键优化：

1. **查询改写与跨语言扩展合并**：存在对话历史或中英跨语种检索需求时，合并为 **≤ 1 次 LLM 调用**同时完成指代消解与目标语言扩展；同时在 `backend/app/adapters/embedding/client.py` 内置中英学术同义词表（覆盖参考文献、消融、位置编码、正弦、正则化、低秩、内在维度、推理延迟等高频术语），在无 LLM 或离线检索模式下同样具备跨语种匹配能力。
2. **批量向量化与有界 LRU 缓存**：多条子查询统一批量调用 `embed_texts`，并对查询向量（`_QUERY_EMBED_CACHE`）与重排结果（`_RERANK_CACHE`）加有界 LRU 缓存。
3. **线程池并发双路检索**：通过 `ThreadPoolExecutor` 并发执行多条子查询的 Qdrant 稠密检索（Dense top-30）与本地 jieba BM25 稀疏检索（Sparse top-30），使用 RRF（`Σ 1/(60 + rank)`）融合后取 top-40 进入重排，并按论文配额筛选最终证据（单篇 top-8 / 跨篇 ≤12）。
4. **批量邻接扩展（消除 N+1 查库）**：当入选短块 `< 150` token 或以未完结句结尾时，通过单次 `or_(and_(...))` 批量 SQL 查询拉取同章节相邻块并拼接，取代逐块查库。

## 3. LangGraph Agentic 研究引擎

Agent 编排位于 `backend/app/agent/graph.py`，采用 **自适应路由（Adaptive Router）** 平衡简单题延迟与复杂题深度：

- **Fast RAG 模式**：单篇简单事实题、元数据查询或用户手动选择“快速模式”，直接走单轮检索 → 生成 → 核验。
- **Agentic Research 模式**：当问题命中多跳、跨章节综合、跨篇比较、表格计算、图文结合或参考文献核验特征（正则触发词含 `结合|综合|参考文献|消融|分别|ablation|reference` 等），或用户选择“深度研究”时，进入 LangGraph 状态图（`Planner → Tool Executor → Reflector` 循环，默认上限 6 步 / 16,000 token / 45s 超时，连续 2 步无新增证据提前收敛并优雅降级）。
- **多片段子问题拆解**：`Planner` 在拆解复合问句时保留完整原问、提炼核心子句，并在涉及参考文献核对时自动追加 `References <拉丁术语>` 专向子查询（上限 4 路）。

### 内置 6 个只读受控学术工具

| 工具名 | 核心能力 | 安全与降级设计 |
|---|---|---|
| `search_papers` | 按章节提示/块类型调用混合检索 + 重排 | 强制注入 `user_id` 与允许的 `paper_ids` |
| `read_section` | 读取指定章节完整有序正文（上限 2500 token） | 解决单 chunk 上下文碎片化 |
| `table_query` | 支持 `list / get / lookup / rank / diff` 精确查表与排序 | 基于结构化单元格网格，不让 LLM 估算数值 |
| `python_calc` | 计算相对提升、均值、标准差等数值表达式 | **严格 AST 白名单解析**，仅允许四则运算与 `math/statistics`，禁止 `import`/IO/属性访问 |
| `inspect_figure` | 送入 VLM 回答图表视觉问题 | 未配置 `VLM_MODEL` 时自动退化返回图注与机器描述 |
| `lookup_external_ref` | 查询 Crossref / arXiv / Semantic Scholar 核验外部文献 | 只读查询且显式标注外部来源，禁止未经确认自动下载 |

## 4. 上下文管理、方法论注入与引用核验

- **上下文与会话记忆（`backend/app/answering/context_manager.py`）**：按 token 预算动态裁剪对话历史并维护 `chat_sessions.memory_summary`，支持用户在前端弹窗查看或编辑会话记忆。
- **精读方法论（`backend/app/services/methodology_service.py`）**：内置结构化论文精读模板并支持自定义，提问框通过 `@` 快捷选择后自动注入系统指令，指导模型按固定框架输出分析。
- **引文解析、图文预览与核验**：
  - 生成阶段（`answer_system.v2`）采用要点/段落级收敛标注（同源证据在要点末尾合并标注，单处 1～2 个编号，工具辅助数据隔离在 `<TOOL_AUXILIARY_DATA>`）；后处理自动剔除越界幻觉引用与伪工具标签；
  - 命中图表块时自动附带切片图 URL，前端通过 `CitationMediaStrip` 直接展示缩略图与放大预览；
  - 批量核验器支持同块（bullet/段落）引用继承核验（前置事实句继承块尾引用并照常核验），标注 `supported / partial / unsupported`，严格模式下自动移除不支持陈述；
  - 点击角标后，定位器在被引 chunk 的 `spans` 内匹配短引语（`exact / fuzzy / block`），驱动 PDF 视图平滑滚动并触发 350ms 荧光笔高亮动效；前端对相邻角标合并为紧凑上标，`supported` 常规引用轻量化展示、异常引用醒目警示。
