# Contributing to PaperLens

感谢你对 **PaperLens（可核验学术论文精读工作台）** 的关注与贡献！我们的核心工程信条是：**每一条模型结论都应能被快速验伪、可度量、可回归**。

除了常规功能与 Bug 修复，我们**特别欢迎两类高价值社区贡献**：
1. **坏版面 PDF 样例**（帮助扩充统一 `DocumentParser` 版面回归集）
2. **引用核验错误样例**（帮助扩充可溯源评测集与数据飞轮）

---

## 1. 本地开发环境与验证门禁

前置环境：Python 3.11 / 3.12 (`uv`)、Node.js 20+。

```bash
# 后端依赖与测试
cd backend
uv sync --all-groups
uv run pytest -q
uv run ruff check app tests

# 前端依赖、类型检查与测试
cd ../frontend
npm ci
npm run typecheck
npm run test
npm run build
```

提交 PR 前请确认以下门禁全部通过：
- **架构红线门禁**：`backend/tests/test_architecture_rules.py`（强制检查 5 条依赖方向规则，如 `domain/` 零外部依赖、`langgraph` 仅限 `agent/`、`mineru` 仅限 `adapters/parsers/`）。
- **解析器回归门禁**：`backend/tests/unit/test_parser_regression.py`（5 类经典学术版面回归不得退化）。
- **安全与隐私红线**：严禁提交私人/未公开论文 PDF、`.env`、`*.db*` 或 `evals/datasets/badcases/`。

---

## 2. 如何贡献「坏 PDF 版面样例」

如果你遇到双栏错序、学术三线表串行、图注丢失、公式残缺或页眉页脚污染正文的情况：
1. 使用 [Bad PDF Sample Issue 模板](.github/ISSUE_TEMPLATE/bad_pdf_sample.md) 提交公开论文的 arXiv ID / DOI（或 CC0 合成最小复现 PDF）。
2. 如希望直接提交代码级回归样例，可在 `backend/app/evals/parser_regression.py` 中新增一个合成构造器与评分函数，并在 `backend/tests/unit/test_parser_regression.py` 中加入断言。
3. 请勿上传受版权保护的闭源付费 PDF。

---

## 3. 如何贡献「引用核验错误样例」

如果你发现系统出现“答对了但引用错”、“引用角标标为支持但原文未提及”或“点击角标无法定位到正确句段”：
1. 使用 [Citation Error Report Issue 模板](.github/ISSUE_TEMPLATE/citation_error_report.md) 反馈论文来源、问题、引用角标状态与预期原文句段。
2. 本地自托管用户也可以直接在问答界面点击某条引用的 **「标错」** 按钮，随后在管理后台调用 `POST /api/admin/flywheel/harvest` 一键沉淀到本地回归集。

---

## 4. 插件化扩展指南

- **新增大模型供应商**：PaperLens 通过 LiteLLM 统一调度，兼容 OpenAI / DeepSeek / 智谱 / Ollama / vLLM 等协议；普通兼容端点无需改核心代码，直接在「设置」页配置即可。
- **新增 PDF 解析器**：实现 `backend/app/adapters/parsers/base.py` 中的 `DocumentParser` Protocol，并在 `factory.py` 注册，然后运行 `evaluate_parser_regression(your_parser)` 验证 5 类版面回归得分。

---

## 5. 分支与提交规范

- 日常开发基于 `develop` 分支切出特性分支（如 `feat/...`、`fix/...`、`explore/...`），`main` 仅保留稳定版本。
- 提交信息遵循 [Conventional Commits](https://www.conventionalcommits.org/)：`feat(scope): ...`、`fix(scope): ...`、`docs(scope): ...`、`test(scope): ...`。
