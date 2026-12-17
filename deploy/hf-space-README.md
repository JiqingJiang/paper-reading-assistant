---
title: PaperLens — 学术文献研读助手
emoji: 📚
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# PaperLens（在线体验沙盒）

**PaperLens** 是一款聚焦**“可核验学术精读”**的全栈 AI 论文工作台：每条模型结论都附带 span 级引用核验角标，点击即可高亮回跳原文精确位置。

> **在线体验说明**
> - 点击首页 **「体验样例论文」** 即可**免配置 API Key** 走通完整精读闭环；如需解析自己的 PDF 或对话，可在 **设置（`/settings`）** 填入你自己的大模型 API Key（静态 Fernet 加密存储）。
> - 当前运行在 Hugging Face Spaces 免费 CPU 沙盒中（默认轻量 PyMuPDF 解析，单文件上限 15 MB / 100 页），**容器重启或休眠后数据会清空**。
> - 如需长期保存文献库或使用 GPU 版 MinerU 解析，请前往 GitHub 仓库本地一键部署：`https://github.com/JiqingJiang/paper-reading-assistant`
