# 架构决策记录（ADR）索引

本目录记录本项目中不可逆或影响全局的关键技术取舍，以及被否决的方案（防止后来者反复踩坑）。

| 编号 | 决策主题 | 状态 |
|---|---|---|
| [ADR-0001](ADR-0001-domain-and-scope.md) | 选题与定位：面向跨专业学生的学术文献研读助手（而非校园外卖/造轮子框架） | accepted |
| [ADR-0002](ADR-0002-rag-framework-llamaindex.md) | RAG 底座选型：采用 LlamaIndex + 防腐层，不自造轮子也不绑定低代码平台 | accepted |
| [ADR-0003](ADR-0003-pdf-parser-mineru.md) | 复杂学术 PDF 解析选型：MinerU 优先（双档位 + 适配器 + AGPL 说明） | accepted |
| [ADR-0004](ADR-0004-vector-store-qdrant.md) | 向量库选型：Qdrant（开发态嵌入模式 + 部署态服务模式 + 原生混合检索） | accepted |
| [ADR-0005](ADR-0005-lightweight-db-queue.md) | 后台任务队列选型：自研轻量 DB 队列，不引入 Celery + Redis | accepted |
| [ADR-0006](ADR-0006-agentic-orchestration-langgraph.md) | Agentic 编排选型：LangGraph + 自适应路由（Fast RAG 旁路 + 硬护栏） | accepted |

## 新增 ADR 规范
每当调整技术栈、核心数据模型或评测阈值时，按 `ADR-XXXX-<slug>.md` 新增文件，包含：背景 → 备选方案 → 决策与理由 → 后果与代价。
