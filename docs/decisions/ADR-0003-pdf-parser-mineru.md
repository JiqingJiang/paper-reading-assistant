# ADR-0003 · 复杂学术 PDF 解析选型：MinerU 优先（双档位 + 适配器）

- 状态：accepted
- 日期：2026-12-13

## 背景
学术论文普遍存在双栏、单双栏混排、跨页表格、中英文混排、数学公式和扫描页。普通文本提取工具（PyPDF2 / PyMuPDF 纯文本）会导致双栏串行、表格错乱、公式丢失。

## 备选方案
1. **PyMuPDF / pdfplumber**：轻量，但无版面理解与公式识别，双栏和复杂表格误差极大。仅保留作为评测消融的 `baseline`。
2. **Docling**：对英文文档和表格不错，开源许可友好（MIT），但中文学术论文与复杂中文公式表现相对弱于 MinerU。保留为 P2 可选对比适配器。
3. **MinerU**：原生面向学术论文与中英文复杂版式，支持 `pipeline`（CPU 可跑）和 `vlm/hybrid`（GPU 高精度）以及官方云 API，在 OmniDocBench 上表现领先。

## 决策
采用 **MinerU 作为默认解析器**，封装在 `DocumentParser` 适配器接口后：
- `standard` 档：MinerU 本地 `pipeline` 后端（支持 CPU 与 ModelScope 国内源下载）；
- `accurate` 档：MinerU 本地 VLM/hybrid 后端（GPU）或官方云 API；
- 并在解析结果之上增加我们自己的后处理流水线（阅读顺序校验、跨页合并、章节树、质量自检与版面框可视化）。

## 后果与许可说明
- MinerU 与 PyMuPDF 采用 **AGPL-3.0** 许可（以当期仓库为准）。教学研究、个人本地运行完全合规；若对外提供网络服务，需遵守 AGPL 开源义务。本项目整体以 AGPL-3.0 兼容方式发布，并在 README 中明确告知。
- 通过适配器隔离，若未来需要纯 MIT/Apache 商用栈，可无缝切换至 Docling 或商业 API 而不改业务代码。
