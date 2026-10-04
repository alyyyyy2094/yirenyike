# 智教慧学 · 学生端

面向**数据结构**单科的**单人自用** AI 学习平台：以自建知识图谱为地基，叠加个人掌握度、错题、卡点等学习状态，让看图、问答、检索、练习、规划五个环节"越用越懂你"。

> 前身是参赛作品《智教慧学》，已裁剪为单人版；历史文档见 [docs/history/](智教慧学-学生端/docs/history/)。

## 仓库结构

```
├── AGENTS.md                  # AI 编码会话入口（文档索引、常用命令、红线、收尾清单）
├── 智教慧学-学生端/            # 项目本体
│   ├── frontend/              #   Vue3 + TS 前端 (:8008)
│   ├── backend/               #   FastAPI 业务后端 (:8006)
│   ├── ai/                    #   FastAPI AI 引擎 (:8001)：Agent / KG 流水线 / RAG
│   ├── local-run/             #   docker-compose（PostgreSQL+AGE+pgvector / Redis）与数据导出
│   ├── docs/                  #   需求 / 技术 / 测试 / STATUS 文档与规划（plans/）
│   └── README.md              #   项目详情入口 ←← 想了解项目先看这个
```

## 快速开始

1. `git clone https://github.com/alyyyyy2094/zhihuijiaoxue.git`
2. 按环境类型重建：见 [docs/测试文档.md](智教慧学-学生端/docs/测试文档.md) 的"环境重建清单"
3. 配置 `.env`（复制 `.env.example`，填入 DeepSeek 兼容 API Key）
4. 启动：`docker compose up -d`（local-run/）→ backend → ai → frontend，浏览器开 http://localhost:8008

详细步骤与常见问题见 [部署指南.md](智教慧学-学生端/部署指南.md)。

## 文档导航

| 想了解 | 去看 |
| --- | --- |
| 项目功能范围（做什么/不做什么） | [docs/需求文档.md](智教慧学-学生端/docs/需求文档.md) |
| 架构与实现细节 | [docs/技术文档.md](智教慧学-学生端/docs/技术文档.md) |
| 当前进展与下一步 | [docs/STATUS.md](智教慧学-学生端/docs/STATUS.md) |
| 协作流程（分支/提交/PR） | [AGENTS.md](AGENTS.md) 的 Git 规范节 |
| 更新历史 | [CHANGELOG.md](智教慧学-学生端/CHANGELOG.md) |
