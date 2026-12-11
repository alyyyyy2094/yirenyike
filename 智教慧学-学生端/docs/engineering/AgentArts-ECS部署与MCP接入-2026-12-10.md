# 一人一课 AgentArts ECS 部署与 MCP 接入记录（2026-12-10）

> 类型：交接 | 状态：部分实现 | 创建：2026-12-10 | 更新：2026-12-10 | 负责人：项目维护者
> 关联：AgentArts 应用 `yirenyike-teaching-agent`；高代码运行时 `yirenyike-highcode`；ECS `ecs-ff19`；MCP `yirenyike-learning-workbench`
> 边界：只代表 2026-12-10 的贵阳一演示环境，不代表生产部署；令牌、密码、MCP 随机路径不入库。
> 2026-12-11 的 47 节目录、Redis 会话与复合意图改造见[P1～P3 改造记录](AgentArts-P1-P3改造-2026-12-11.md)；已部署 `teaching-agent:v7`，Caddy 新增 `/catalog-<随机>` 与 `/session-<随机>`。

## 结论

在华为云西南-贵阳一 2C4G ECS 上完成一套可公网访问的“一人一课”演示后端：

- PostgreSQL 16 + Apache AGE 1.5.0 + pgvector 0.5.0，恢复 `chuma` 迁移 060 全量数据（75 学生 / 512 题 / 403 切片 / 8 任务）。
- Redis 7、backend（FastAPI :8000）、最小 AGE 只读服务（复用 `ai/app/kg_pipeline` 查询代码）。
- Caddy 以 Let's Encrypt 短周期 **IP 证书**提供 HTTPS：`https://<ECS 公网 IP>`。
- 公网 MCP（Streamable HTTP）以能力路径暴露，Caddy 注入 30 天学生 JWT；AgentArts 自定义 MCP 成功发现 7 个工具并完成应用部署。
- AgentArts 网页渠道验证：`read_learning_evidence` 返回 6.3 真实证据（掌握度 1.17、作答 9、错题 7、待复习 6）；`simulate_example` 返回 BFS 步骤并被原样采用。

## 高代码运行时（2026-12-10 晚，全量搬运）

低代码单智能体的「API Key 认证」在部署弹窗中被平台禁用，无法生成 `AGENTARTS_API_KEY`。因此把完整 `agents/learning_agent` 服务部署到 ECS，并新建 **AgentArts 高代码运行时**作为比赛入口：

- **完整 Agent 服务**：ECS 容器 `chuma-agent`（镜像 `yirenyike_agent:latest`，端口 8081），依赖 `PLANNING_SERVICE_TOKEN` 与 DeepSeek 配置；backend `.env` 设 `PLANNING_AGENT_URL=http://agent:8081`。
- **backend 全量辅导**：`POST /api/learning/sections/tutor` 由 backend 构造来源/错题/先修/证据上下文，再委托 `agents/learning_agent` 的 `/tutor-section`，返回 answer/focus/check_question/citations。
- **Caddy 能力路径**：新增 `/tutor-<随机>` → 重写 `/api/learning/sections/tutor` 并注入同一学生 JWT，供运行时无密钥调用。
- **高代码运行时**：`yirenyike-highcode`（ID `fd295a04-18dd-475a-97f5-1613b2ba270d`），ARM64 镜像 `swr.cn-southwest-2.myhuaweicloud.com/yirenyike2026/teaching-agent:v3`，监听 8080，入站认证 **API Key**，环境变量仅 `MCP_URL` 与 `TUTOR_URL`。
- **运行时编排**：证据/演算/练习/来源/续接任务走确定性 MCP 工具并直接格式化；其余教学问题走 backend 全量辅导。镜像代码见 `agentarts/highcode/`，调用脚本见 `call_agent.py`。
- **验证（API Key 调用）**：6.3 证据 200（掌握度 1.17 / 作答 9 / 错题 7 / 待复习 6）；BFS 演算 6 步队列；6.3 与 7.2 全量辅导返回 answer/focus/检查题/来源。调用地址与 Key 只保存在本机临时文件，不入库。
- **注意**：运行时详情页的 API Key 名称/值显示 `--`，但用创建时生成的 Key 实测 200；Key 由 DEW 托管。

## 拓扑

```text
AgentArts 低代码应用 / 高代码运行时 yirenyike-highcode（API Key）
        │  HTTPS（运行时入站 API Key；低代码网页渠道由平台托管）
        ▼
https://<ECS 公网 IP>  ── Caddy（LE IP 证书，default_sni）
        │
        ├── /mcp-<随机>    ── 重写 /api/learning/mcp + 注入 Bearer 学生 JWT
        ├── /tutor-<随机>  ── 重写 /api/learning/sections/tutor + 注入 Bearer 学生 JWT
        └── /*             ── backend:8000
                              ├── db:5432（AGE + pgvector）
                              ├── redis:6379
                              ├── agent:8081（完整 agents/learning_agent 三角色服务）
                              └── ai:8000（最小 AGE 图只读服务）
```

## 关键资源

| 资源 | 值 |
| --- | --- |
| ECS | `ecs-ff19`，2 vCPU / 4 GiB，Ubuntu 22.04，西南-贵阳一，公网 `<ECS 公网 IP>` |
| 应用 | `yirenyike-teaching-agent`，AgentArts agentId `747366a6-ee74-4fb4-9b2c-a7c919fe160e` |
| 知识库 | `data-structures-47`（47 节 + 4 篇笔记） |
| MCP | `yirenyike-learning-workbench`，7 个只读工具 |
| 已部署版本 | `v20261210142355`（2026-12-10 14:24，含 5 个小节 UID 对照） |
| 高代码运行时 | `yirenyike-highcode`（ID `fd295a04-18dd-475a-97f5-1613b2ba270d`），ARM64 镜像 `teaching-agent:v3`，API Key 入站，8080 |
| 数据库 | `chuma`，迁移 060；75 学生 / 512 题 / 403 切片 / 8 学习任务 |
| 演示账号 | 学生 66 `a@demo.local`（密码不入库） |

## 部署步骤（可复现）

### 1. 网络与基础环境

1. 安全组入方向放通 22/80/443。
2. 安装 `docker.io` 与 `docker-compose`，启用 Docker。
3. 国内网络要点：
   - Debian `deb.debian.org` 直连约 65 KB/s，构建时切到 `http://repo.huaweicloud.com/debian`。
   - PyPI 切到 `https://repo.huaweicloud.com/repository/pypi/simple`。
   - 基础镜像走 `docker.m.daocloud.io`（AGE、python、redis、caddy）。
   - 华为 PG 镜像的 pgvector 索引与池文件不一致（索引 0.5.1、池缺文件），直接下载并 `dpkg -i` 与镜像 PG16 匹配的 0.5.0 包。

### 2. 数据库与数据恢复

1. DB 镜像：`apache/age:release_PG16_1.5.0` + `postgresql-16-pgvector_0.5.0`。
2. 用 `pg_dump` 全库导出 `chuma_060.sql`（26 MB，含 `ag_catalog`、`age`、`pg_trgm`、`vector`）。
3. 恢复前去掉 `\restrict` / `\unrestrict` 元命令（旧 psql 不识别），再 `psql -U chuma -d chuma`。
4. 唯一报错：`schema "ag_catalog" already exists`。镜像初始化已创建该 schema，`CREATE EXTENSION IF NOT EXISTS age` 仍成功；数据与扩展校验正常。

### 3. backend

1. 镜像基于 `python:3.12-slim`，构建阶段安装 `build-essential libpq-dev`，`pip wheel` 后运行阶段离线安装。
2. `.env` 关键项：
   - `DATABASE_URL=postgresql+asyncpg://chuma:chuma@db:5432/chuma`
   - `REDIS_URL=redis://redis:6379/0`
   - `AI_SERVICE_URL=http://ai:8000`
   - `JWT_ACCESS_TOKEN_EXPIRE_MINUTES=20160`（14 天）
   - `GRAPH_SNAPSHOT_TIMEOUT_SECONDS=20`（默认 2 秒对首拉 358 节点/941 边偏紧）
   - `AI_SERVICE_TOKEN` 与 `SERVICE_TOKEN` 取同一强随机值
3. 容器监听 8000，不映射公网端口，仅由 Caddy 经 `appnet` 访问。

### 4. 最小 AGE 只读服务（`ai`）

backend 的掌握度/证据链路通过 `AI_SERVICE_URL/kg/graph/data` 拉整图，而不是直连 AGE。ECS 上不部署完整 AI 引擎（含模型、OCR、worker），只复用 `ai/app/kg_pipeline` 的查询代码：

- 复制 `ai/app/config.py`、`ai/app/db/{__init__,dsn}.py`、`ai/app/engines/llm/{client,profiles}.py`、`ai/app/kg_pipeline/*`。
- 入口只暴露 `GET /kg/graph/data`（校验 `X-Service-Token`）与 `/health`。
- 启动参数：`AGE_HOST=db`、`AGE_PORT=5432`、`AGE_DB=chuma`、`AGE_USER=chuma`、`AGE_PASSWORD=chuma`。
- 验证：358 节点 / 941 边；backend 的 `read_learning_evidence` 由 503 恢复为真实数据。

### 5. HTTPS

1. 华为云对未备案域名的 80/443 会按 Host/SNI 拦截：`*.sslip.io`、`*.nip.io` 的 ACME HTTP-01 返回 403，TLS-ALPN 被重置；IP 直连正常。
2. 改用 **IP 证书**：Caddy `tls { issuer acme { profile shortlived } }`，HTTP-01 以 IP 为 Host 通过。
3. 很多客户端对 IP 不发送 SNI，需加全局 `default_sni <ECS 公网 IP>`，否则握手报 `tlsv1 alert internal error`。
4. 证书约 6 天有效，Caddy 自动续期；IP 变更需重新签发。

### 6. 公网 MCP 与 AgentArts

1. 学生 JWT：在 backend 容器内用 `JWT_SECRET_KEY` 签发 30 天只读学生令牌，写入 ECS 本地文件（`chmod 600`，不入库）。
2. Caddy 增加能力路径（随机 16 位十六进制）：`handle /mcp-<随机>*` → `rewrite * /api/learning/mcp`，`header_up Authorization "Bearer <令牌>"`。
3. AgentArts「开发中心 > 智能体管理 > yirenyike-teaching-agent > MCP 服务 > 创建 MCP > 空白创建」：
   - 类型 HTTP；
   - URL 填 `https://<ECS 公网 IP>/mcp-<随机>`；
   - 鉴权“无需鉴权”（令牌由 Caddy 注入）；
   - 安装后平台发现 7 个工具，全部添加。
4. 提示词增加工具路由与演示约束（6.3 `section_uid`、`course_id=1`、演算统一 A/B/C/D/E、工具步骤原样采用、思考用中文且不复述参数）。
5. 提交版本并部署：模型 API Key 用 MaaS 创建（`API Key 管理`，仅显示一次）；入站身份认证选 IAM；部署成功后 API 渠道与网页渠道分别发布。

## 验证记录

| 项目 | 命令/入口 | 结果 |
| --- | --- | --- |
| HTTPS 健康 | `GET https://<ECS 公网 IP>/health` | 200 `{"status":"ok"}` |
| MCP 初始化 | `POST /mcp-<随机>` `initialize` | 200，协议 2025-06-18 |
| MCP 工具 | `tools/list` | 7 个：find_reference / find_exercise / simulate_example / read_learning_evidence / list_resumable_runs / read_learning_memory / resolve_learning_target |
| 6.3 证据 | `read_learning_evidence` | 掌握度 1.17、作答 9、正确 1、错题 7、待复习 6 |
| 跨章节证据 | `read_learning_evidence` | 2.3 单链表 0.9/18/6；3.2 栈的应用 1.1/9/2；6.4 最小生成树 0.7/12/1；7.2 线性表上的查找 1.79/7/1 |
| BFS 演算 | `simulate_example` | A–E 无向图，队列步骤 5 步，访问序 A→B→C→D→E |
| AgentArts 预览 | 问“读取 6.3 学习证据” | 调用 `read_learning_evidence`，答案与库内一致 |
| AgentArts 部署 | 版本 `v20261210142355` | “部署成功”，API/网页渠道已发布 |
| 网页渠道 | 24h 链接 | 初次发布（`v20261210135956`）时 6.3 证据与 BFS 演算通过；分享范围已在“资源配置”改回“所有租户可用”；更新到 `v20261210142355` 后网页渠道请求报 `AgentArts.11010304`，旧链接同样报错，待平台侧排查 |
| 预览调试 | 控制台预览 | 6.3、3.2、7.2 证据与 BFS 演算均通过，工具调用链可见 |
| 高代码运行时 | `POST /runtimes/yirenyike-highcode/invocations` + API Key | 6.3 证据 200；BFS 6 步；6.3/7.2 全量辅导返回 answer/focus/检查题/来源 |

## 已知边界与风险

- **未备案域名拦截**：80/443 对未备案 Host/SNI 拦截，当前只能用 IP 证书；无法使用普通域名和标准 443 SNI。
- **证书与链接时效**：IP 证书约 6 天；网页渠道链接 24 小时过期，演示前需重新生成并更新录屏脚本。
- **网页渠道运行时错误**：分享范围已改回“所有租户可用”，但更新到 `v20261210142355` 后网页渠道请求返回 `AgentArts.11010304`（旧链接同样报错）；运行时日志近 1 小时无数据，疑似请求在网关层被拦截，预览调试仍正常。演示前需平台侧排查或回退运行版本，必要时用控制台预览/API 渠道录制。
- **高代码依赖 ECS**：`yirenyike-highcode` 的 `MCP_URL`/`TUTOR_URL` 指向 ECS；ECS 关机时只能返回工具不可用，不能完成真实辅导。比赛调用前先开机。
- **高代码 Key 位置**：`AGENTARTS_API_KEY` 由 DEW 托管，创建时生成；本机临时文件保存，未写入仓库。运行时详情页显示 `--` 不表示 Key 无效，实测 200。
- **高代码成本**：运行时规格 2000mCPU/8192MiB，空闲 15 分钟休眠；ECS 与运行时分别计费，演示结束应关机/释放。
- **推理展示**：DeepSeek-V4.1-Flash 在前端展示“深度思考”，提示词已约束中文且不复述参数，但仍可能显示推理内容；演示时可折叠该区块。
- **AI 能力不完整**：最小服务只有 `/kg/graph/data`，RAG、OCR、规划、题目分析等依赖完整 AI 引擎的接口不可用。
- **演示凭据**：DB 密码为演示值；MCP 能力 URL 等同该学生只读权限；令牌、密码、随机路径均不入库。
- **运维**：单机、无备份/监控/多副本；ECS 按需计费，演示结束后应关机或释放，避免持续计费。
- **前端**：学生端工作台未部署到 ECS；竞赛演示以 AgentArts 网页 + 本机工作台为准。

## 复现材料

- 仓库现有可复用：`backend/Dockerfile`、`local-run/Dockerfile.db`、`ai/app/kg_pipeline/`、`backend/tools/runbook/mcp_local_smoke.py`、`backend/tools/runbook/split_textbook_for_agentarts.py`。
- 本次环境补丁（镜像源、pgvector 0.5.0、Caddy IP 证书、最小 AGE 服务）尚未入库；如需长期复现，建议在 `agentarts/deploy/` 增加脱敏后的 compose、Caddyfile 模板与最小服务 Dockerfile。
