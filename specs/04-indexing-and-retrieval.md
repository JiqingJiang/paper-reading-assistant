# 04 · 切块、索引与检索（Indexing & Retrieval）

> 状态：v0.1 · 底座是 LlamaIndex + Qdrant；本模块的亮点是**结构感知切块、上下文标题、中英跨语言混合检索、按论文配额的重排、可校准的拒答阈值**。所有策略都可通过配置切换，用于消融实验（见 09）。

## 1. 切块（Chunking）

### 1.1 Chunk 领域模型（`domain/chunk.py`）

```python
class Chunk(BaseModel):
    id: str                       # f"{paper_id}:c{seq}"
    paper_id: str
    seq: int                      # 文内顺序，用于邻接扩展
    kind: Literal["text", "abstract", "table", "figure", "equation_context"]
    block_ids: list[str]
    spans: list[Span]             # 汇总所有块的 spans，供高亮
    section_path: list[str]
    text: str                     # 展示与送入 LLM 的正文（Markdown）
    embed_text: str               # 用于向量化的文本（含上下文标题，见 1.3）
    token_count: int
    lang: Literal["zh", "en", "mixed", "other"]
    page_start: int; page_end: int
    index_version: str            # 切块策略+模型版本的哈希，变更即需重建
```

### 1.2 切块策略（配置 `CHUNK_STRATEGY`）

| 策略 | 规则 | 用途 |
|---|---|---|
| `fixed` | 全文拼接成纯文本，按 512 token、重叠 64 切分，无结构信息 | **基线**，仅评测用 |
| `structure`（默认） | 见下 | 生产 |

`structure` 规则：
1. **不跨章节**：同一 `section_path` 内，按阅读顺序累积 PARAGRAPH / LIST_ITEM / CODE / ALGORITHM 块，目标 450 token、上限 800 token；单块超上限时按句子切分（中文按 `。！？；`，英文按句号 + 缩写白名单）。
2. **行间公式**（EQUATION）并入其前一段所在的 chunk；若因此超上限，可以超出到 1000 token。
3. **摘要**单独一个 chunk（`kind=abstract`），中英文摘要各一个。
4. **每个表格单独一个 chunk**（`kind=table`）：`表注 + Markdown 表格 + 表脚注`；超过 800 token 的表按行切分，每片重复表头。
5. **每个图单独一个 chunk**（`kind=figure`）：`图注 + 图片描述（若有，标注"机器描述"）`。
6. **不进入问答索引**：页眉页脚、目录、作者单位信息、参考文献条目（参考文献单独存表，用于引用链接与综述的参考文献生成）、致谢（可配置）。
7. token 计数统一使用一个 tokenizer（`tiktoken cl100k_base` 近似即可），写在 `indexing/tokenizer.py`。

### 1.3 上下文标题（Contextual Chunk Header）

`embed_text = f"{论文短标题} | {' > '.join(section_path)}\n{text}"`。

理由：论文正文大量出现"我们的方法""该模型"等指代，仅靠段落本身无法检索到；加入论文标题与章节路径可显著提高召回。这一点必须在消融实验中验证（09 §5 实验 E-C2）。

P2 可选：`contextual` 策略，用 LLM 为每个 chunk 生成 1–2 句上下文摘要拼在前面（成本较高，作为消融对照）。

## 2. 索引（Indexing）

- **Qdrant 单 collection `chunks`**，命名向量：
  - `dense`：bge-m3 稠密向量（维度以模型实际输出为准，启动时自检），余弦距离；
  - `sparse`：稀疏向量（见下），启用 IDF modifier。
- **稀疏向量来源**（配置 `SPARSE_MODE`）：
  - `bm25`（默认）：本地计算 BM25 词项权重。中文用 jieba 分词，英文用小写 + 词干化（简单规则即可）+ 停用词表。实现可借助 LlamaIndex/Qdrant 生态现有组件，但必须保证中文分词正确。
  - `bge_m3_sparse`：本地部署 bge-m3 时可使用其稀疏输出（P2，消融对照）。
- **payload**：`user_id, paper_id, chunk_id, kind, lang, section_path, page_start, page_end, index_version`；对 `user_id`、`paper_id`、`kind` 建 payload 索引。
- **租户隔离**：所有检索请求必须带 `user_id` 与 `paper_id IN (...)` 过滤条件，该过滤在 `adapters/vectorstore` 层强制添加，上层无法绕过（有单测）。
- **Embedding 缓存**：按 `sha256(embed_text + model)` 缓存在 SQL 表，重建索引时复用。
- **生命周期**：删除论文 → 删除其向量、chunk 记录与文件；切块策略或 embedding 模型变更 → `index_version` 变化 → 管理员可触发全量重建（worker 任务）。
- Chunk 文本同时存一份在 SQL（`chunks` 表），Qdrant 只存检索所需 payload；展示以 SQL 为准。

## 3. 检索流水线

```mermaid
flowchart LR
  Q[用户问题+历史] --> QR[查询改写<br/>独立问句]
  QR --> XL[跨语言扩展<br/>补充目标语言查询]
  XL --> RT{路由}
  RT -->|元数据类| MD[直接读 metadata]
  RT -->|表格数值类 P1| TB[表格检索+代码工具]
  RT -->|一般| HS[混合检索<br/>dense+sparse]
  HS --> RRF[RRF 融合]
  RRF --> RR[Rerank + 论文配额]
  RR --> NE[邻接扩展]
  NE --> TH{最高分 ≥ τ?}
  TH -->|是| CTX[证据编号与上下文组装]
  TH -->|否| REF[拒答路径]
```

### 3.1 查询理解
1. **查询改写（P0）**：有对话历史时，用 LLM 把追问改写为独立问句（"它在哪个数据集上测试的" → "论文 X 的方法在哪些数据集上进行了实验评估"）。无历史时跳过以省成本。
2. **跨语言扩展（P0）**：若问题语言与目标论文主语言不同（根据 `metadata.lang`），用 LLM 额外生成一条目标语言的查询，并保留专业术语原文。多条查询分别检索后统一融合。
3. **子问题分解（P1）**：跨篇比较类问题（"A 和 B 的损失函数有何不同"）分解为 ≤ 3 个子查询。
4. **路由（P1）**：规则优先 + LLM 兜底分类：`metadata`（作者/年份/期刊）、`table_numeric`（含"多少/最高/对比数值"且提到数据集或指标）、`general`。

### 3.2 混合检索与融合
- 每条查询：dense top-30 + sparse top-30（参数可配）。
- 融合：**RRF**，`score = Σ 1/(60 + rank)`，取融合后 top-40 进入重排。

### 3.3 重排与配额
- bge-reranker-v2-m3 对 top-40 打分。
- **单篇模式**：取 top-8。
- **跨篇模式**：先保证每篇被选论文中、重排分 ≥ τ_paper 的最佳 chunk 至少入选 1 个（最多 2 个），剩余名额按分数补齐，总数 ≤ 12。避免一篇论文霸占全部上下文。
- `RERANK_PROVIDER=none` 时直接用 RRF 结果（消融对照）。

### 3.4 邻接扩展（P1）
入选 chunk 的 `token_count < 150` 或以未完结句子结尾时，拼接同一章节内的下一个 chunk（总 token 预算内）。

### 3.5 拒答阈值 τ
- 若重排后最高分 < τ，进入拒答路径（见 05 §4）。
- τ **不得拍脑袋设定**：在评测集的"可回答 / 不可回答"问题上扫描阈值，选使 F1（拒答判断）最高的值，写入配置并在评测报告中记录（09 §4.4）。
- 未启用 rerank 时使用独立的 RRF 阈值或关闭拒答阈值（只依赖生成阶段的拒答）。

### 3.6 上下文组装
- 证据按"论文 → 文内顺序"排序后编号 `[1]..[n]`，每条附：论文短名、章节路径、页码、kind。
- 总上下文预算默认 6000 token（可配）；超出时按重排分从低到高丢弃。
- 输出 `RetrievalResult { queries, evidences: list[RetrievedChunk], max_score, route, timings }`，完整写入问答 trace。

## 4. 精确高亮定位（从 chunk 到句子）

引用最终要高亮到**句子级**，而检索单位是 chunk：
1. 生成阶段要求模型对每个引用给出**原文短引语**（quote，≤ 40 字/词，见 05）。
2. 定位器在被引 chunk 的 `spans` 范围内查找 quote：
   - 数字版 PDF：用 PyMuPDF `page.search_for(quote, clip=span.bbox)` 获得精确矩形（处理连字符与换行差异：先归一化空白，查不到再用 quote 前后各 12 字符的片段查找）；
   - 找不到（OCR 页、公式、表格）：退化为高亮整个块的 bbox。
3. 输出 `Citation.highlights: list[Span]` 与 `match_level: exact | fuzzy | block`，`match_level` 计入评测（定位精度）。

## 5. 验收标准

1. 单测：`structure` 切块不跨章节、表格/图片独立成块、页眉页脚与目录不入索引、上下文标题格式正确、超长块按句切分。
2. 单测：向量库适配层在缺少 `user_id` 过滤时抛异常；跨用户检索返回空。
3. 集成测试：中文问题检索英文论文，目标段落进入 top-8（用 fixtures 中预设的 5 个问答对）。
4. 评测：达到 09 §4 的检索阈值，并完成消融实验 E-C1、E-C2、E-R1、E-R2。
