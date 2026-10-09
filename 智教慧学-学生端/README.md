# 智教慧学 · 学生端（单人自用学习平台）

面向**数据结构**单科（内容范围已由 408 考研 + 数据库原理收窄，见 [docs/需求文档.md](docs/需求文档.md)）的**单人自用**学习平台。当前保留知识图谱、题目练习、学习分析、AI 对话（Agent/GraphRAG）等核心能力；教师端、互动专区已随定位变更移除。

> 本 README 以仓库中的实际代码为准。AI 编码会话请先读仓库根 [AGENTS.md](../AGENTS.md)——那里有全部文档的索引。新方向的规划见 [docs/plans/](docs/plans/)。

## 当前已接通功能

- 注册、登录、个人资料编辑和 JWT 会话（单用户角色）。
- 学习仪表盘：个人信息、学科进度、AI 学习分析、"为你推荐"（未做新题按掌握度薄弱加权，薄弱知识点的题优先）和历史题目入口。
- 知识图谱探索：选择图谱、查看节点与边、搜索知识点、查看节点详情和关联题目、按掌握度档位染色、双击知识点查看 1-hop 关联子图。
- 笔记追加合并：上传笔记与基准图做差集预览，确认后合并落库，浮动章节按 BGE 语义相似度挂载进基准章节树；跨章收编拦截保证笔记不会把其他章已有知识点"收编"进自己的章节子树（题库/复习路径不跨章串味）；合并内容切片进入 RAG 检索域（deep 问答可引用笔记出处）。
- 期末急救：上传往年试卷（PDF/MD/TXT）→ LLM 结构化拆题 → 按知识点挂接基准图（置信度分级+低置信度人工确认，试卷不建图）→ 单卷考点统计 → 多卷聚合 ROI 复习路径（考频×分值×薄弱，可复算）→ 薄弱点一键去练。

急救统计后端支持 `GET /api/exam/overview?kg_graph_id=图ID`：同名知识点按图分开，个人掌握度核对当前课程图与兼容UID；新增图ID/UID/冲突标记。接口与C接入边界见 [B期末急救统计接口](docs/B期末急救统计接口.md)。本次后端修复已通过125项测试与独立库HTTP，页面按所选图接入仍待C验收。
- 错题共性：按知识点/题型汇总当前错题（已接真实接口，不诊断具体误区）；可选「AI 归纳误区」按知识点提炼共性理解偏差与补救建议（软证据仅供参考）；「再练一组」带知识点直进刷题流。
- 卡点本：做题页"题目问答"换题时自动提炼候选卡点（判入困惑信号、排除好奇与操作请求），确认制——用户在候选卡点「记入」才落库；按知识点分组展示、标记解决、一键重做；同点多条卡点 AI 归并（确认制）；所有对话模式（快速/深度/智能体）自动注入未解决卡点上下文，回答针对性回应历史困惑。
- 题目练习：单选、多选、判断、填空和简答题；提交后保存做题记录。
- 做题闭环：客观题自动判定，填空题按空计分，简答题调用 AI 按 10 分制评分，并据此更新知识点/学科掌握度。
- 做题记录和按学科筛选的错题记录。
- AI 助学：快速回答、深度回答、Agent 智能体三种模式，支持流式输出、工具调用过程和知识图谱命中结果展示。
- 学习规划：按学科综合 AI 分析、知识掌握、做题情况生成规划，对数据不足提供兜底状态。
- OCR 文档解析：上传 PDF 或图片，异步查询任务并下载 ZIP 结果。
- 知识图谱自动构建：上传 PDF/Markdown/TXT（可勾选设为基准图），并发抽取（默认 4 路）带 chunk 级进度条与构建质量报告（失败切片/剪枝/章节覆盖率/耗时）；基准图重建后可做版本迁移（学习记录不清零）。
- 基准库管理：图谱按"基准图/资料图"分级——基准图是笔记合并的目标并受误删保护，资料图可自由删除重建；按分级过滤清单、点击徽标切换分级。

## 系统架构

```text
浏览器
   │  /api/*
   ▼
backend（FastAPI：认证、业务数据、网关）
   ├── HTTP + X-Service-Token ──► ai（FastAPI：LLM、Agent、OCR、KG Pipeline）
   ├── PostgreSQL（业务表、AGE 图、pgvector 文档切片）
   └── Redis（KG 异步队列、任务结果缓存）
                                      │
                                      ├── 远程/本地 OpenAI 兼容模型
                                      ├── OCR VLM 服务（MinerU HTTP client，未部署时降级）
                                      ├── BGE embedding 服务（bge-small-zh-v1.5，:8010 自建容器）
                                      └── 可选 MCP Server
```

### 知识图谱构建流程

`POST /api/kg/build` 上传文件后，后端保存临时文件（mkstemp 服务端命名 + 扩展名白名单）、写入 `kg_graphs` 元数据并把任务发送到 Redis。AI worker 随后执行：

1. PDF/图片通过 OCR 转成 Markdown；Markdown/TXT 可直接读取。
2. 按 Markdown 标题层级和段落切分文档。
3. 根据章节路径生成 `Chapter` 节点。
4. 调用知识图谱模型抽取知识点和关系。
5. 合并、去重、挂载章节节点，并可抽取跨章节依赖。
6. 将图写入 Apache AGE。
7. 使用 BGE embedding（bge-small-zh-v1.5，512 维，经 `BGE_M3_*` 配置项接入）生成文档切片向量，写入 PostgreSQL 的 `document_chunks` 表。

### Agent 与 RAG

Agent 通过 OpenAI function calling 决定是否调用工具。目前代码内置的主要工具包括：

- `search_kg`：查询 AGE 中的知识节点，未精确命中时可用节点向量进行语义降级搜索。
- `read_document`：执行"向量粗排 → AGE 图信号融合 → Reranker 精排"的文档检索（Reranker 已从部署移除，第三阶段自动降级为两阶段）。
- MCP 工具：AI 服务启动时读取 `MCP_SERVER_URLS`，动态注册可用的 Streamable HTTP MCP Server 工具。

## 技术栈

| 层次 | 当前实现 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Vue Router、Pinia、Element Plus、Tailwind CSS |
| 可视化 | ECharts、Three.js、3d-force-graph、AntV G6、Monaco Editor、Marked、KaTeX |
| 业务后端 | FastAPI、SQLAlchemy asyncio、asyncpg、Pydantic Settings、Alembic |
| 认证 | JWT（`python-jose`）和密码哈希（`passlib/bcrypt`） |
| AI 服务 | FastAPI、OpenAI 兼容 HTTP 客户端、Agent/ReAct 流程、MinerU、NetworkX、PyTorch/PyG |
| 数据库 | PostgreSQL、Apache AGE、pgvector、pg_trgm |
| 队列与缓存 | Redis、APScheduler |
| 外部能力 | 远程/本地 LLM、OCR VLM、BGE-M3、BGE-Reranker、可选 MCP |

## 项目结构

```text
.
├── frontend/                 # Vue 3 前端（仅学习端页面）
│   ├── src/pages/student/    # 仪表盘、图谱、练习、AI 助学、OCR、建库等页面
│   ├── src/components/       # 聊天、图谱可视化等组件
│   └── src/router/           # 路由与登录态守卫（无角色区分）
├── backend/                  # 业务后端
│   ├── app/api/              # 认证、学习、练习、AI/OCR/KG 网关
│   ├── app/services/         # 业务服务和掌握度聚合
│   ├── app/models/           # SQLAlchemy 模型
│   └── alembic/versions/     # 数据库迁移（含历史遗留的教师端表）
├── ai/                       # AI 引擎
│   ├── app/agent/            # Agent 编排、工具注册和数据查询工具
│   ├── app/kg_pipeline/      # OCR → 切片 → 抽取 → AGE/pgvector
│   ├── app/engines/          # LLM、RAG 接口和客户端
│   └── app/tasks/            # Redis worker 和 APScheduler
├── docs/                     # 需求/技术/测试/状态文档，规划方案（docs/plans/）
├── local-run/                # 本地中间件编排（AGE + pgvector 的 PostgreSQL、Redis）
├── test-docs/                # 知识图谱构建测试语料
└── .env.example              # 环境变量模板
```

## 环境要求

- Node.js 18+（前端 Vite；建议 `npm ci`）。
- Python 3.11+。
- PostgreSQL：必须提供 Apache AGE、pgvector 和 pg_trgm 扩展——直接用 `local-run/docker-compose.yml`。
- Redis 7+。
- OpenAI 兼容 LLM、OCR VLM（可不部署，对应功能降级）、embedding 服务（包内自带轻量容器；Reranker 已移除）。

## 配置环境变量

```powershell
Copy-Item .env.example .env
```

至少检查：`DATABASE_URL`、`AGE_*`（与 PostgreSQL 同实例）、`AI_SERVICE_URL`、`AI_SERVICE_TOKEN`/`SERVICE_TOKEN`（两者相同值）、`REMOTE_MODEL_*`（实际使用的模型）、`OCR_VLM_URL`、`BGE_M3_URL`（配套 `BGE_M3_DIM=512`、`BGE_M3_MODEL_NAME=bge-small-zh-v1.5`，按部署指南 2.1 节启动）、可选 `MCP_SERVER_URLS`。

## 本地开发启动

### 1. 启动 PostgreSQL 和 Redis

```powershell
Set-Location local-run
docker compose up -d
```

`Dockerfile.db` 基于 `apache/age:release_PG16_1.5.0` 镜像加装 pgvector，已满足知识图谱和 RAG 的扩展要求。

### 2. 安装并迁移 backend

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8006
```

### 3. 启动 ai

```powershell
Set-Location ai
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001
```

### 4. 启动 frontend

```powershell
Set-Location frontend
npm ci
npm run dev
```

`vite.config.ts`：前端 `http://localhost:8008`（strictPort），`/api` 代理到 `http://localhost:8006`。

从零重建整套环境的完整步骤（含数据库数据还原）见 [部署指南.md](部署指南.md)。

## 常用接口

刷题流`GET /api/practice/next-question`、`GET /api/practice/question-status`要求有效学生JWT；核对当前课程图与最新作答归属，分数题按六分线进入三态，未判分不记错题。参数、空态与C联调边界见[刷题流联调接口](docs/B刷题流联调接口.md)。

| 模块 | 典型接口 |
| --- | --- |
| 认证 | `POST /api/auth/register/student`、`POST /api/auth/login`、`GET /api/auth/me`、`PUT /api/auth/profile` |
| AI 个性化 | `POST /api/ai/agent/chat`、`POST /api/ai/chat/quick`、`POST /api/ai/chat/deep`（需学生登录；服务端注入学习画像，客户端不得指定他人身份或自填画像；真实模型双账号验收已通过 2026-10-07） |
| 学习与掌握度 | `GET /api/learning/progress`、`GET /api/learning/dashboard-progress`、`GET /api/learning/mastery/hierarchy`、`POST /api/learning/mastery/batch`（需登录；节点名 → 掌握度 0~1，附 UID/作答统计/档位；空名单返回空结果，详见 docs/B掌握度接口.md）；旧手工覆盖 course/knowledge POST 接口已移除，掌握度由做题记账 |
| 下一题推荐 | `POST /api/practice/recommendation/next`（严格登录；非LLM规则推荐、排除本轮已展示题、返回理由与无答案题干；页面待接，见 docs/B下一题推荐接口.md） |
| 题目练习 | `GET /api/practice/questions`、`POST /api/practice/submit`、`GET /api/practice/exercise-records`、`GET /api/practice/next-question`（刷题流抽题：未做优先+错题重现，可按章节知识点/来源试卷过滤）、`GET /api/practice/question-status`（课程题目做题三态） |
| 错题统计 | `GET /api/mistakes/patterns`（需登录；可选 course_id、limit；当前错题客观汇总，前端错题共性页已接入，见 docs/B错题统计接口.md） |
| 卡点记录 | `POST/GET /api/stuck-points`、`PATCH/DELETE /api/stuck-points/{id}`（严格登录；统一卡点记录，支持PUT兼容、{total,items}列表，学生确认及图谱核对，见 docs/B卡点记录接口.md） |

| 图谱 | `GET /api/knowledge/graphs`、`POST /api/kg/build`、`GET /api/kg/build/status/{task_id}`、`GET /api/kg/graph/data`、`GET /api/kg/graph/neighbors`（节点 1-hop 关联子图） |
| 错题统计 | `GET /api/mistakes/patterns`（需登录；可选 course_id、limit；当前错题客观汇总，前端错题共性页已接入，见 docs/B错题统计接口.md）、`POST /api/mistakes/insight`（需登录；LLM 按知识点归纳共性误区与补救建议，软证据仅供参考，失败降级空归纳） |
| 巩固闭环 | 卡点CRUD见上；`POST /api/stuck-points/{id}/redo`（该知识点题目 idList）、`POST /api/ai/analysis/stuck_extract`（卡点提炼：做题问答会话→候选卡点，确认制不落库）、`GET /api/review/due`、`GET /api/review/forecast`、`POST /api/review/{id}/grade`（SM-2 三档自评）、`DELETE /api/review/{id}`、`GET/PUT /api/preferences`（偏好档位；均需登录，2026-10-08 落地） |
| 图谱 | `GET /api/knowledge/graphs`（可 `?scope=base|material` 分级过滤）、`PUT /api/knowledge/graphs/{id}/scope`（改分级；base 图删除受保护）、`POST /api/kg/build`（可传 scope）、`GET /api/kg/build/status/{task_id}`（processing 附 chunk 级进度）、`GET /api/kg/build/quality/{kg_graph_id}`（构建质量报告）、`GET /api/kg/graph/data`、`GET /api/kg/graph/neighbors`（节点 1-hop 关联子图） |
| 图谱追加合并 | `POST /api/kg/merge/upload`、`GET /api/kg/merge/preview/{task_id}`、`POST /api/kg/merge/confirm/{task_id}`、`POST /api/kg/merge/discard/{task_id}` |
| 图谱版本迁移 | `POST /api/kg/migration/plan`（三级配对预览：同名/别名/向量）、`POST /api/kg/migration/confirm/{task_id}`（确认制改写学习记录并把基准角色交给新图；均需登录） |
| 我的资料 | `GET /api/materials`、`GET /api/materials/{id}`（原版全文）、`DELETE /api/materials/{id}`（删存档+检索切片，图谱知识保留） |
| 期末急救 | `POST /api/exam/papers`（上传试卷解析）、`GET /api/exam/papers/status/{task_id}`、`GET /api/exam/papers/{id}`、`PUT /api/exam/questions/{id}`（人工改挂）、`POST /api/exam/papers/{id}/confirm`、`POST /api/exam/papers/{id}/ingest`（卷题入库可练，M3）、`DELETE /api/exam/papers/{id}`、`GET /api/exam/overview`（聚合+ROI 复习路径）、`POST /api/exam/advice`（LLM 建议文案）、`POST /api/exam/answers`（服务间，批量生成卷题答案；均需登录） |
| AI 对话 | `POST /api/ai/chat/quick`、`POST /api/ai/chat/deep`（可选 `source_document_ids` 指定资料问答）、`POST /api/ai/agent/chat`（SSE） |
| 引导练习 | `POST /api/ai/chat/guided`（B网关与解析/确认就绪，上游显式区分单图/禁止检索；AI专用生成和页面待接，不能当作完整引导教学） |
| AI 分析 | `POST /api/ai/analysis/stu_analysis`、`POST /api/ai/analysis/learning_plan`、`POST /api/ai/analysis/question` |
| AI 分析 | `POST /api/ai/analysis/stu_analysis`、`POST /api/ai/analysis/learning_plan`、`POST /api/ai/analysis/question`、`POST /api/ai/analysis/stuck_extract`（卡点提炼）、`POST /api/ai/analysis/stuck_distill`（卡点归并）、`POST /api/ai/analysis/mistake_insight`（错题误区归纳） |
| OCR | `POST /api/ocr/tasks`、`GET /api/ocr/tasks/{task_id}`、`GET /api/ocr/tasks/{task_id}/result` |

## 当前限制与未完成项

1. `frontend/Dockerfile` 不存在；中间件请用 `local-run/` 编排。
2. Alembic 迁移仍会创建历史遗留的 teachers/classes 等表（迁移文件是历史，不追溯修改）；ORM 已不再映射它们。
3. 部分学生接口使用可选认证并在无凭据时回退到用户 ID 1；正式部署前应补齐服务端鉴权。
4. `/rag/query/stream` 当前使用 `deepseek_profile()`；quick以直答提示词与512 token上限区分，`quick_profile()`仍供Agent使用。

## 路线图（docs/plans/）

1. **改善项 1 追加合并**：已落地（2026-10-05 起，含 BGE 向量挂载兜底、合并描述 LLM 融合摘要、切片进检索域、别名归并前半）——后续迭代为构建期自动实体对齐与基于别名的存量掌握度迁移（改善项 7）；
2. **改善项 3 + 2**：图谱分级标记（基准图/资料图）+ 自建个人基准库；
3. **个性化落地**（见《个性化落地方案》P0/P1/P2）：P0（图谱掌握度染色、回答深度自适应、掌握度批量接口）已落地并通过真实模型双账号验收（2026-10-07）；P1（卡点本、SM-2 复习队列、偏好设置）已落地（2026-10-08）；P1 剩余：加权抽题、薄弱加权检索、错题共性 LLM 误区归纳。

## 相关文档

- [需求文档](docs/需求文档.md)（当前定位的唯一事实来源）
- [技术文档](docs/技术文档.md)、[测试文档](docs/测试文档.md)、[项目状态](docs/STATUS.md)、[更新日志](CHANGELOG.md)
- [个性化落地方案](docs/plans/智教慧学-个性化落地方案.md)
- [个性化输入与消费思路](docs/plans/智教慧学-个性化输入与消费思路.md)
- [改善项清单（知识导入方向）](docs/plans/智教慧学-改善项-知识导入.md)
- [知识导入缺陷分析](docs/plans/智教慧学-知识导入-缺陷分析.md)

简答提交契约（2026-10-09）：POST /api/practice/submit必须学生JWT；评分不可用/非法结果/AI既有失败标记返回503且本次不保存，客户端应保留输入供重试。有效0分正常记账。原图阅卷及真实模型评分质量待联调。
