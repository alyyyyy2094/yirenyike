# AGENTS.md — AI 会话须知

> 本文件是每个 AI 会话的入口，**每次会话开始必读**；其余文档按"文档索引"按需读取，勿全量读取。
> 最后更新：2026-11-04（补充 Agent 服务入口、文档规范与收尾同步项）

## 项目一句话

**一人一课**：面向**数据结构**单科的多账号学习平台（一人一账号）。2026-10-15 用户明确要求支持学生账号隔离：私人资源与学习状态仅本人可用，共享教材/题库只读，仍无教师/管理员角色。内容范围仍为**只做数据结构**（2026-10-04 收窄）。

## 架构速览

```
frontend (Vue3 :8008) ──/api──► backend (FastAPI :8006)
                                     ├──X-Service-Token──► ai (FastAPI :8001)
                                     ├──X-Service-Token──► agents (FastAPI :8081) ──► DeepSeek API
                                     ▼
                          PostgreSQL :5432 (业务表 + AGE 图 + pgvector)
                          Redis :6379 (KG 构建队列)
```

`agents/learning_agent` 只经后端服务令牌委托，不直连浏览器；Agent 与 AI 服务职责不同，不要混用端口或配置。

| 目录 | 职责 |
| --- | --- |
| `智教慧学-学生端/frontend/` | Vue3 + TS + Vite，aly 深色工作台；接口契约以 README 接口表、路由与实际类型为准 |
| `智教慧学-学生端/backend/` | 业务后端：认证、练习、掌握度聚合、AI/OCR/KG 网关（纯转发） |
| `智教慧学-学生端/ai/` | AI 引擎：KG 七步构建流水线、三阶段 RAG、OCR、Redis worker |
| `智教慧学-学生端/agents/learning_agent/` | 独立 Agent 服务：规划/诊断/辅导三角色、受保护 :8081、模型 Schema 与离线测试 |
| `智教慧学-学生端/local-run/` | docker-compose（chuma-db / chuma-redis）+ 数据导出 db_dump.sql |
| `智教慧学-学生端/docs/` | 本项目全部文档（索引见下） |
| `docker-images/` | 离线数据库镜像 tar 包（不入库） |

## 文档索引（按需读取）

| 文档 | 何时读 |
| --- | --- |
| `智教慧学-学生端/docs/README.md` | 按主题找文档——接口、验收、审计、工程记录与当前 Agent 建设的统一导航 |
| `智教慧学-学生端/docs/STATUS.md` | **每次会话开始**——当前进展、进行中任务、已知问题、下一步 |
| `智教慧学-学生端/docs/engineering/Agent开发交接-2026-11-03.md` | 接续 Agent 开发前——当前分支、环境、接口、验证边界和下一轮 |
| `智教慧学-学生端/agents/learning_agent/README.md` | 改 Agent 代码或契约前——启动、配置、Schema 版本与服务边界 |
| `智教慧学-学生端/docs/文档规范.md` | 新增/移动文档前——命名、元信息、索引与单一事实源规则 |
| `智教慧学-学生端/docs/技术文档.md` | 改 backend / ai / agents 代码前，读对应模块章节 |
| `智教慧学-学生端/docs/需求文档.md` | 决定"做什么/不做什么"之前 |
| `智教慧学-学生端/docs/测试文档.md` | 声称"完成"之前，照它验证 |
| `智教慧学-学生端/docs/协作流程图.md` | 不熟悉分支/PR 流程时——日常拉取、推送与合并的全流程图 |
| `智教慧学-学生端/CHANGELOG.md` | 了解功能演进历史 |
| `智教慧学-学生端/README.md` | 面向人的项目入口（接口总表在这里） |
| `智教慧学-学生端/部署指南.md` | 环境搭建问题 |
| `智教慧学-学生端/docs/plans/*.md` | 需要设计背景或历史决策时（**决策记录，只读不改写**） |

分类约定：接口说明放 `docs/interfaces/`，验收/试测放 `docs/verification/`，只读审计/复核放 `docs/audits/`，工程/交付记录放 `docs/engineering/`；外部研究沿用 `docs/refs/`。计划按 `docs/plans/README.md` 的主题索引查找，历史路径迁移见 `docs/engineering/文档目录整理记录-2026-11-01.md`。

## 常用命令（Windows，Git Bash）

```bash
# 中间件（首次或重启用）
cd 智教慧学-学生端/local-run && docker compose up -d
# 还原数据库数据（测试账号/图谱/题目）
docker exec -i chuma-db psql -U chuma -d chuma < 智教慧学-学生端/local-run/db_dump.sql

# ① 后端 :8006
cd 智教慧学-学生端/backend && .venv/Scripts/python.exe -m uvicorn app.main:app --port 8006
# ② AI 服务 :8001
cd 智教慧学-学生端/ai && .venv/Scripts/python.exe -m uvicorn app.main:app --port 8001
# ③ 前端 :8008（strictPort，被占用会直接报错）
cd 智教慧学-学生端/frontend && npm run dev
# ④ 后台 worker（可选）：.env 设 EMBED_WORKER=false 时单独消费任务队列（chuma:tasks），
#    使 OCR/建图等重任务与在线问答分处独立进程、互不阻塞（默认内嵌在 ② 里，无需单独起）
cd 智教慧学-学生端/ai && .venv/Scripts/python.exe -m app.tasks.worker
# ⑤ Agent :8081（解释器/配置在工程外；本机示例，按 Agent README 或交接页替换路径）
cd 智教慧学-学生端/agents/learning_agent && \
  "E:/agentarts/.venv/Scripts/python.exe" -B -m learning_agent.service \
  --env-file "E:/agentarts/config/planning.env" --port 8081
```

验证类：

```bash
# ai 单元测试（目前仅覆盖 kg_pipeline 剪枝/分层/prompt/跨章节）
cd 智教慧学-学生端/ai && .venv/Scripts/python.exe -m pytest tests/ -q
# 前端类型检查
cd 智教慧学-学生端/frontend && npx vue-tsc --noEmit
# backend 导入冒烟
cd 智教慧学-学生端/backend && .venv/Scripts/python.exe -c "import app.main"
# Agent 单元测试（仓库版无需模型 Key；解释器按环境替换）
cd 智教慧学-学生端/agents/learning_agent && \
  "E:/agentarts/.venv/Scripts/python.exe" -m unittest discover -s tests -v
# 文档自检（链接/索引/元信息/轮次索引/验收边界/过期措辞）
cd 智教慧学-学生端 && python tools/check_docs.py
# 数据库迁移（空库时）
cd 智教慧学-学生端/backend && .venv/Scripts/python.exe -m alembic upgrade head
```

环境说明：仓库不含 node_modules / .venv / .env / Docker 镜像；新机器拉取后的重建步骤见 `docs/测试文档.md` 的"环境重建清单"。

## 红线（违反即事故）

1. **永不提交**：`.env`（含 API Key）、`node_modules/`、`.venv/`、`.python-runtime/`、`*.tar.gz`、`.mimosa/`；
2. **只 commit 不 push**：push 远端、合并入 main 必须用户明确确认后执行；
3. `docs/plans/` 是决策记录：**只新增，不改写不删除**；
4. 注释、文档、commit message 一律中文；代码遵循各服务现有风格（backend 的 service 层模式、ai 的 dataclass + 降级路径模式、agents 的 dataclass + Protocol + 严格 JSON Schema 模式）；
5. 改 `.env.example` 新增配置时，必须同步 `backend/app/core/config.py` 或 `ai/app/config.py`，反之亦然；agents 的模型/服务令牌配置在工程外，新增配置须同步 `agents/learning_agent/README.md`，只写配置名，不写实际值；
6. **图谱名字挂接纪律**：任何新的图谱节点名字挂接代码，归一化必须走 `normalize_name`、关系词必须走既有词表常量，禁止出现第二套归一化逻辑（详见 docs/plans/一人一课-图谱决策-节点稳定UID与名字挂接纪律.md）。
7. **「默认关闭」≠「未使用」**：任何「退场 / 删除 / 视为死代码」默认关闭的组件或开关前，必须先核对部署侧 `.env` 实际配置（`TEACHING_RUNTIME_*` 等），确认没有显式启用、也没有被别处引用；只在计划里凭「代码默认值为 False」就判定可删即事故（AM-08 曾据此删掉本机在用的 P4/P5，已 revert #169/#172）。

## Git 规范（多人协作）

> 2026-10-04 起仓库进入**多人协作开发**；2026-10-15 追加的学生账号隔离见需求文档，不扩展教师/班级体系。（边界与设计见 `docs/plans/一人一课-多账号隔离-底图与资料边界.md`）

- **main 只进 PR**：任何改动（含文档）一律从最新 main 切分支，完成后发 Pull Request；禁止直接 commit 到 main、禁止直接 push main；
- **开工前先同步主线**（2026-10-05 约定）：每次开工先查看 GitHub 上 main 是否有更新（`git fetch origin` 后对比本地 main），有更新则 `git pull` 拉取最新仓库，再开始本次对话的工作；
- **分支按对话粒度**（2026-10-05 约定）：每个 AI 对话开工时从最新 main 切**一个**分支（`feature/<日期或主题>`、`fix/<…>`、`docs/<…>`），对话内所有功能/修复/文档改动都提交到这一个分支——不要每做一个小功能就另切分支；发 PR 前 `git pull --rebase origin main`；
- commit message：`<type>: <中文一句话>`，type ∈ feat / fix / docs / refactor / test / chore；
- **一个 commit 只做一件事**；代码改动与其配套的文档更新放同一个 commit；
- **高冲突文件约定**：
  - alembic 迁移：动数据库前先 `alembic heads` 确认单 head，迁移文件随分支及时合入，避免多 head 分叉；
  - `local-run/db_dump.sql`：重新导出前先在 PR/群里说明，避免覆盖他人测试数据变更；
- `docs/STATUS.md` 是共享任务板：开工前读"进行中/待办"防撞车，认领任务时标注负责人，收尾立即更新并提交。

## 任务收尾清单（每次写完代码必须逐条执行）

1. **更新 `docs/STATUS.md`**：勾掉完成的、补上发现的、刷新"更新日期"；
2. **`CHANGELOG.md` 追加一条**：日期 + type + 一句话（同一版本内追加即可）；
3. **更新其他受影响的文档**（对照下表，没涉及的跳过）：

   | 本次改动 | 需同步 |
   | --- | --- |
   | API 接口增删改 | `README.md` 接口表 + 对应前端调用模块 |
   | Agent 契约 / 模型 Schema 变更 | `docs/interfaces/` + `agents/learning_agent/README.md` + 对应验收 |
   | 数据模型 / 迁移 | `docs/技术文档.md` 数据模型节 + alembic 迁移文件 |
   | 前端页面 / 路由 | `frontend/src/router/index.ts` |
   | 构建流程 / 部署 / 依赖 | `部署指南.md` / `docs/测试文档.md` |
   | 文档新增 / 移动 | `docs/文档规范.md` + `docs/README.md`（计划另补 `docs/plans/README.md`） |
   | 功能完成或放弃 | `docs/STATUS.md` + `CHANGELOG.md` |

4. **验证后再 commit**：按 `docs/测试文档.md` 的验证清单执行对应检查；改文档先运行 `python tools/check_docs.py`；
5. **commit**：格式见上方 Git 规范。
