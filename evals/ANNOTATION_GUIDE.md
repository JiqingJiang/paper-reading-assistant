# 自建评测集标注规范（Annotation Guide）

> 适用于 `parse_inhouse30`、`zh_paper_qa200`、`cross_paper30`、`verify_pairs300`、`compare_gold120`。

## 1. 通用原则
1. **可公开再分发优先**：自建集优先选用开放获取（CC-BY / arXiv CC-BY）论文，在 `DATASET_CARD.md` 中记录每篇论文的来源与许可。
2. **禁止数据泄漏**：任何用于调参（如拒答阈值 τ）或调提示词的样本划入 `dev` 折，最终论文/简历报告只汇报 `test` 折成绩。
3. **双人一致性校验**：每个自建集抽取 20% 样本由两人独立标注；答案一致率或证据重合率 < 0.8 时，先修订本规范再重标。

## 2. 问答与证据标注（`zh_paper_qa200` / `cross_paper30`）
每条样本 JSONL 字段：
```json
{
  "id": "zh_001",
  "paper_ids": ["p01"],
  "question_type": "factual | table_numeric | cross_section | unanswerable",
  "question": "...",
  "answer": "标准参考答案（不可回答题填 null）",
  "evidences": [
    {"paper_id": "p01", "page": 4, "quote": "PDF 中可原样搜到的连续原文片段"}
  ]
}
```
- `quote` 必须能在 PDF 原文中原样定位（至少 15 字/10 词，避免泛泛短语）。
- `unanswerable` 题必须由两人确认论文全文确实未提及，且问题要贴近论文主题（防止过于离谱导致拒答虚高）。

## 3. 解析标注（`parse_inhouse30`）
- 覆盖 D1–D8 八类版式（见 `specs/03-document-parsing.md §1`）。
- 标注内容：每页正文块的**正确阅读顺序前缀列表**、双栏衔接点列表、页眉页脚样本、图/表数量，以及 6 张典型复杂表格的标准 HTML。
- 可先用辅助脚本导出初稿，再人工逐页核对修正。

## 4. 引用核验标注（`verify_pairs300`）
- `supported`：被引证据合在一起能够直接推导出该句的全部事实陈述；
- `partial`：证据支持句子的一部分，但句子包含额外未在证据中出现的数字/限定/结论；
- `unsupported`：证据与句子无关、矛盾，或张冠李戴（把他人工作说成本论文工作）。

## 5. 裁判校准（Judge Calibration）
- 从 `qasper_dev200` 与 `zh_paper_qa200` 合计抽 100 条系统输出，由人工按 `prompts/judge_correctness.md` 的 0/1/2 细则独立打分；
- 计算裁判与人工的一致率及 **Cohen's κ**；κ < 0.6 时禁止采信该裁判指标，必须修改裁判提示词或更换裁判模型后重校。
