# ADR-0002 · RAG 底座选型：LlamaIndex + 领域防腐层

- 状态：accepted
- 日期：2026-12-13

## 背景
项目要求在成熟框架之上做出应用层亮点，避免重复造基础组件（向量库封装、LLM 客户端、重排接口等），同时又要支持细粒度的结构感知切块、引用坐标透传、消融实验和可控的确定性工作流。

## 备选方案
1. **纯手写所有 RAG 组件**：工作量大、样板代码多，违背"基于框架做应用亮点"的初衷。
2. **Dify / RAGFlow 低代码二次开发**：上手快，但难以精确控制 PDF 块级坐标（bbox）透传、句子级引用核验 UI 交互以及逐层消融实验。
3. **LlamaIndex（核心底座）+ 领域防腐层**：复用 LlamaIndex 的 Node、QdrantVectorStore、Retriever、Postprocessor、LLM/Workflow 抽象，同时禁止 LlamaIndex 类型穿透 `domain/` 和 `services/`。

## 决策
选择方案 3。

## 后果
- 优势：开发效率高；核心亮点代码（后处理、切块、引用核验、评测）保持干净、独立、易于单测和面试讲解。
- 代价：需要编写少量 adapter 转换代码，并由 `test_architecture_rules.py` 强制约束边界。
