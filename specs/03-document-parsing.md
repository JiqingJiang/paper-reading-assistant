# 03 · PDF 文档解析（Document Parsing）

> 状态：v0.1 · 本模块是整个项目质量的地基："垃圾进，垃圾出"。解析错了，检索和引用全部失真。
> 原则：**版面分析模型用 MinerU，不自研；我们的价值在"统一文档模型 + 后处理修正 + 质量自检 + 可视化 + 评测"。**

## 1. 必须支持的文档类型（测试语料分类）

实现与测试必须覆盖下列 8 类，每类在 `backend/tests/fixtures/pdfs/` 至少放 1 份可公开再分发的样例（见 10 文档版权说明），在评测集里每类至少 5 份：

| 代号 | 类型 | 典型难点 |
|---|---|---|
| D1 | 英文双栏会议论文（ACL / IEEE / CVPR 模板） | 双栏阅读顺序、跨栏通栏图表、脚注、公式 |
| D2 | 英文单栏 arXiv 预印本 | 长公式、算法伪代码块、附录 |
| D3 | **单双栏混排**：标题/摘要通栏 + 正文双栏；页中出现通栏大图后又回到双栏 | 分"带"（band）排序，最容易出错 |
| D4 | 中文期刊论文（双栏，中英文双摘要） | 中英混排、中文标点、图题"图 1"、页眉期刊名 |
| D5 | 中文学位论文（单栏、目录、页眉章名、页码罗马数字） | 目录页识别、章节层级"第一章 / 1.1 / （一）" |
| D6 | 表格密集型论文（多层表头、合并单元格、跨页表） | 表格结构、数值单元格 |
| D7 | 扫描版 PDF（无文字层） | 需 OCR；中英文 OCR |
| D8 | 公式密集型（数学/物理） | 行内与行间公式 LaTeX 化 |

## 2. 解析档位（Parser Tiers）

| 档位 | 实现 | 场景 | 用户可见 |
|---|---|---|---|
| `standard`（默认） | MinerU 本地 `pipeline` 后端 | CPU 可跑；中英文；OCR 自动判定 | 是 |
| `accurate` | MinerU 本地 VLM/hybrid 后端（需 GPU），或 MinerU 官方云 API（需 token） | 复杂版式、解析质量报告提示低质量时重解析 | 是（未配置时置灰并说明原因） |
| `docling`（P2） | Docling | 解析器横向对比评测 | 仅管理员 |
| `baseline` | PyMuPDF 按原始文本流提取，**不做版面分析** | **只用于评测消融**，证明版面分析的价值 | 否 |

所有档位都实现同一接口：

```python
class DocumentParser(Protocol):
    name: str
    def parse(self, pdf_path: Path, workdir: Path, options: ParseOptions,
              progress: Callable[[int, int], None]) -> ParsedDocument: ...
```

`ParseOptions` 至少包含：`lang_hint`（auto/ch/en）、`force_ocr`、`enable_formula`、`enable_table`、`page_range`、`timeout_s`。

> 实现提示：MinerU 的 CLI 参数、输出文件名与字段（如 `content_list.json`、`middle.json`）随版本变化。适配器开发前必须先用当期版本跑一次样例并记录真实输出结构，把**字段映射表**记录在 M2 的 `docs/devlog/` 中并同步到适配器注释。坐标体系（像素/归一化/PDF 点）必须核实，并用"版面框叠加"可视化人工确认。中文公式识别等开关以官方文档为准。

## 3. 统一文档模型（`domain/document.py`）

所有下游模块只依赖此模型，**不得读取解析器原始输出**。

```python
class BBox(BaseModel):          # PDF 坐标系，单位 point，原点左上角
    x0: float; y0: float; x1: float; y1: float

class Span(BaseModel):          # 一个块可能跨栏/跨页（合并后），用多个 Span 记录全部原文位置
    page: int                   # 0-based
    bbox: BBox

class BlockType(str, Enum):
    TITLE = "title"; HEADING = "heading"; PARAGRAPH = "paragraph"; LIST_ITEM = "list_item"
    ABSTRACT = "abstract"; KEYWORDS = "keywords"; AUTHOR_INFO = "author_info"
    TABLE = "table"; TABLE_CAPTION = "table_caption"; TABLE_FOOTNOTE = "table_footnote"
    FIGURE = "figure"; FIGURE_CAPTION = "figure_caption"
    EQUATION = "equation"; CODE = "code"; ALGORITHM = "algorithm"
    FOOTNOTE = "footnote"; REFERENCE_ITEM = "reference_item"; TOC = "toc"
    PAGE_HEADER = "page_header"; PAGE_FOOTER = "page_footer"; PAGE_NUMBER = "page_number"

class Block(BaseModel):
    id: str                     # 稳定 ID：f"{paper_id}:{page}:{seq}"
    type: BlockType
    order: int                  # 全文阅读顺序（0..N），已排除页眉页脚
    spans: list[Span]           # 至少 1 个
    text: str                   # Markdown 文本；行内公式用 $...$
    heading_level: int | None   # HEADING 专用，1=章
    section_path: list[str]     # 如 ["3 Method", "3.2 Encoder"]
    lang: Literal["zh", "en", "mixed", "other"]
    latex: str | None           # EQUATION 专用
    table_html: str | None      # TABLE 专用（保留合并单元格）
    table_cells: list[list[str]] | None  # TABLE 专用，展开后的二维网格，供数值工具使用
    image_path: str | None      # FIGURE/TABLE 截图（相对 DATA_DIR）
    caption_block_id: str | None  # FIGURE/TABLE ↔ 对应图注/表注
    description: str | None     # 视觉模型生成的图片描述（标注 machine_generated）
    confidence: float | None
    source_parser: str

class Page(BaseModel):
    index: int; width: float; height: float
    image_path: str             # 页面渲染图（150 DPI），用于缩略图与 VLM
    is_ocr: bool
    columns_detected: int       # 1 / 2 / 3，供质量报告

class PaperMetadata(BaseModel):
    title: str | None; title_alt: str | None      # 中文论文的英文标题等
    authors: list[str]; year: int | None; venue: str | None
    doi: str | None; arxiv_id: str | None
    abstract: str | None; abstract_alt: str | None; keywords: list[str]
    lang: Literal["zh", "en", "mixed"]

class ParseQuality(BaseModel):
    pages: int; ocr_pages: int
    blocks_by_type: dict[str, int]
    garbled_ratio: float        # 疑似乱码字符比例
    order_disagreement: float   # 解析器顺序 vs 启发式顺序的差异（0-1）
    empty_pages: list[int]
    warnings: list[str]         # 人话提示，如"第 3 页阅读顺序可能有误"
    score: float                # 0-100 综合分，< 60 时前端建议使用 accurate 档位

class ParsedDocument(BaseModel):
    schema_version: str = "1.0"
    paper_id: str
    parser: str; parser_version: str
    pages: list[Page]
    blocks: list[Block]         # 含页眉页脚（order = -1），便于可视化
    metadata: PaperMetadata
    references: list["ReferenceEntry"]  # 参考文献条目（P1 结构化）
    quality: ParseQuality
```

## 4. 后处理流水线（我们自己的工程亮点）

解析器原始输出 → 适配器映射为 `Block` 列表 → 依次经过以下步骤（每步是一个独立、可单测的纯函数 `list[Block] -> list[Block]`，可在配置中开关，以便做消融实验）：

| # | 步骤 | 规则要点 | 优先级 |
|---|---|---|---|
| P1 | 坐标归一化 | 全部转换为 PDF point、左上原点；越界裁剪 | P0 |
| P2 | 页眉页脚/页码剔除 | 解析器已标注的直接采用；另做**跨页重复文本检测**：位于页面上下 8% 区域、在 ≥ 30% 页面重复出现（数字归一化后）的文本判为页眉页脚 | P0 |
| P3 | 阅读顺序校验与修复 | 见 §5 | P0 |
| P4 | 断行与连字符修复 | 英文行尾 `-` 连字符合并（`informa-\ntion → information`，保留真实复合词如 `state-of-the-art`，用词表判断）；中文行间不得插入空格；中英混排在中英文交界处保留一个空格 | P0 |
| P5 | 跨栏/跨页段落合并 | 前一段末尾无终止标点（`.?!。？！；:`）且下一段（按阅读顺序）以小写字母或中文非标题字符开头、且二者都是 PARAGRAPH → 合并，`spans` 追加 | P0 |
| P6 | 章节层级构建 | 识别编号模式：`1` / `1.1` / `1.1.1`、`I.` / `A.`、`第一章` / `一、` / `（一）` / `1.` ；结合解析器给出的标题层级；为每个块填充 `section_path` | P0 |
| P7 | 特殊区段识别 | 摘要（Abstract / 摘要）、关键词、参考文献（References / 参考文献 / Bibliography）、致谢、附录、目录（TOC 页：大量"……页码"行） | P0 |
| P8 | 图表与图注绑定 | 按距离 + 编号正则（`Figure 3` / `Fig. 3` / `Table 2` / `图 3` / `表 2`）绑定；正文中出现"如表 2 所示"记录引用关系（P1） | P0 |
| P9 | 参考文献条目化 | 拆分为条目；P1 用 LLM/规则抽取作者、标题、年份、 venue；正文 `[12]` / `(Smith et al., 2020)` 可链接到条目 | P1 |
| P10 | 语言标注 | 按块检测 zh/en/mixed（字符统计即可） | P0 |
| P11 | 表格网格展开 | `table_html` → `table_cells`（展开合并单元格，多层表头拼接为 `上层/下层`） | P1 |
| P12 | 图片描述 | 可选：调用 VLM 为 FIGURE 生成 ≤ 120 字描述，标注机器生成 | P1 |
| P13 | 元数据抽取 | 首页（及第二页）前若干块 + PDF 内置元数据 → LLM 结构化输出（JSON Schema 约束）→ 规则校验（年份范围、DOI 正则）；中文论文同时抽取中英文标题/摘要 | P0 |
| P14 | 质量报告 | 计算 `ParseQuality`，生成人话 `warnings` | P0（基础）/P1（完整） |

## 5. 阅读顺序校验与修复（P3 详细规则）

**策略：默认信任解析器顺序，用启发式顺序做"第二意见"。差异大时修复或告警。**

启发式排序算法（对每页单独执行）：
1. 取该页所有非页眉页脚块，计算页面内容区宽度 `W`。
2. **通栏块识别**：宽度 ≥ 0.6W 且横跨页面中线的块视为通栏块（标题、摘要、通栏图表）。
3. 以通栏块为分隔，把页面自上而下切成若干"带"（band）。
4. 每个非通栏带内，按块中心 x 坐标做一维聚类（间隙阈值 = 0.05W）确定栏数（1–3）。
5. 带内顺序：先左栏自上而下，再右栏自上而下；带与带之间按 y 排序。
6. 图注紧跟其图/表。

修复决策：
- 计算两种顺序的归一化 Kendall-tau 距离 `d`，写入 `quality.order_disagreement`。
- `ORDER_REPAIR=auto`（默认）：`d > 0.3` 且解析器为 `pipeline` 档时采用启发式顺序，并在 warnings 中注明"第 X 页已自动修正阅读顺序"；VLM 档默认信任解析器。
- `ORDER_REPAIR=off`：只记录不修复（用于消融实验）。
- 页与页之间按页码顺序拼接；跨页续段由 P5 处理。

## 6. 产物存储

```text
DATA_DIR/papers/{paper_id}/
├── original.pdf
├── pages/{page:04d}.png        # 150 DPI 渲染图
├── figures/{block_id}.png      # 图片与表格截图
├── raw/{parser_name}/          # 解析器原始输出（调试与重放用，可配置是否保留）
├── parsed.json                 # ParsedDocument（schema_version 管理）
└── quality.json
```

`parsed.json` 是后续所有步骤的唯一输入；**重新切块 / 重建索引不需要重新解析**（解析最慢，必须可复用）。

## 7. 异常与边界

| 情况 | 行为 |
|---|---|
| 加密/需密码的 PDF | 拒绝，提示"请先移除密码保护" |
| 超过 300 页 / 50 MB | 拒绝并提示上限（管理员可配置） |
| 部分页面解析失败 | 其余页面照常入库，失败页列入 `quality.empty_pages` 与 warnings，状态仍为 `ready`（带黄色告警） |
| 整篇解析超时（默认 `20 min` + `10 s/页`） | 状态 `failed`，可重试或换档位 |
| 无文字层 | 自动走 OCR（MinerU 自动判定或 `force_ocr`），`Page.is_ocr = true` |
| 解析器进程崩溃/OOM | worker 捕获并标记失败，不影响其他任务；记录错误摘要（不记录全文） |

## 8. 验收标准

1. **单元测试**：P2、P4、P5、P6、P7、P8、P10 每个步骤至少 5 个用例（含中文与英文）。阅读顺序启发式至少覆盖：单栏、双栏、D3 混排（通栏图把双栏切成上下两带）。
2. **集成测试**：fixtures 中每类 PDF 跑完整解析，断言：
   - D1/D3：双栏页上，左栏末段的下一个块是右栏首段（基于预先标注的块文本前缀断言）；
   - D4：中英文摘要都被识别为 ABSTRACT，`metadata.title` 与 `title_alt` 均非空；
   - D5：目录页被识别为 TOC，且不进入问答索引；
   - D6：表格数与人工标注一致，表格 `table_html` 非空；
   - D7：至少 90% 页面 `is_ocr = true` 且文本非空；
   - 所有类型：页眉页脚不出现在 order ≥ 0 的块中。
3. **评测指标**：达到 `09-evaluation.md §3` 的解析阈值。
4. **可视化验收**：FR-06 版面框叠加图中，所有块的框与原文位置对齐（误差肉眼不可见），截图存入当期 devlog。
