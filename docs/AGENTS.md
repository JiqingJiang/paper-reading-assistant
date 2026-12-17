# AGENTS.md — Documentation (`docs/`)

`docs/` 是 PaperLens **全程 SDD（Spec-Driven Development）的唯一活规格与项目技术文档中心**，同时面向开发者与 AI Agent（统一使用中文，技术术语保留英文）。

## 文档职责划分

| 目录 / 文件 | 职责 |
|---|---|
| [architecture.md](architecture.md) | 系统全景架构、依赖铁律、前后端代码地图、进程队列、LiteLLM 调度、数据表与 API 契约 |
| [rag-and-agent.md](rag-and-agent.md) | PDF 解析、结构化切块、混合检索、LangGraph Agent 工具与引用核验规格 |
| [evaluation-and-observability.md](evaluation-and-observability.md) | 评测集、RAGAS、版面回归、Trace 监控与数据飞轮规格 |
| [security-and-privacy.md](security-and-privacy.md) | 密钥加密、SSRF 防护、多租户隔离与隐私边界规格 |
| [development-and-deployment.md](development-and-deployment.md) | 本地环境、一键启动与 Docker 生产部署指南 |
| [testing.md](testing.md) | 测试分层、按改动面选跑规则与测试隔离约定 |
| [core-guidelines/](core-guidelines/README.md) | 编号硬性研发规范（`CG-G*` / `CG-B*` / `CG-F*` / `CG-P*`） |
| [defensive-patterns/](defensive-patterns/README.md) | 已验证的架构级暗坑与防御模式，改对应模块前按需读取 |

## 维护与同步纪律

1. **编码期文档冻结（防反复改文档）**：正在写代码、调 Bug 或试探方案时，**严禁边改代码边改 `docs/`**，也严禁在 `docs/` 下新建任何临时计划或阶段草稿。
2. **确认收口后一次性同步**：当代码实现已跑通并经用户确认（或用户显式输入 `/sync`）时，若本次改动改变了架构边界、接口契约、数据表或工程规范，再一次性更新对应的 `docs/` 文件，保持规格与代码同步。
3. **单一事实源与平实表达**：同一条规则或契约只在一个权威位置定义，其他文档用不带行号的相对 Markdown 链接引用（由 `scripts/verify_agent_context.py` 机械校验）；只写当前有效事实与边界，禁止拟人化比喻、禁止写调试流水账。
