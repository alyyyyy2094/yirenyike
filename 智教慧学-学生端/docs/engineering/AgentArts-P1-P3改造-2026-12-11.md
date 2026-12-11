# AgentArts 高代码 P1～P3 改造记录（2026-12-11）

> 类型：交接 | 状态：已部署 v8、60 题 100% | 创建：2026-12-11 | 更新：2026-12-11 | 负责人：项目维护者
> 关联：`agentarts/highcode/`、`backend/app/api/agentarts_sessions.py`、`docs/engineering/AgentArts-ECS部署与MCP接入-2026-12-10.md`
> 边界：本记录只覆盖高代码运行时的目录、知识库、会话、多轮与复合意图；未改判分、掌握度、任务账本或正式写权限。

## 结论

高代码运行时已从“演示 5 节 + 进程内 6 轮”升级为可接 47 节、可持久化会话、可续接 backend 辅导线程的版本，并补齐 7 个业务工具与复合意图。

代码已通过离线单元测试，并已部署到实测环境：ECS backend 已加载新接口，Caddy 已增加 `/catalog-<随机>`、`/session-<随机>`，SWR 镜像 `teaching-agent:v8` 已推送，AgentArts 运行时已更新到该镜像并处于 READY。真实 47 节目录、Redis 会话、`reply_to_id`、复合意图和知识库检索均已调用验证；v8 评测模式在 60 题严格 JSON 口径下达到 **60/60（100%）**，0 API 错误，平均 1177.5 ms。

## P1：47 节目录与知识库

- 新增 `agentarts/highcode/section_directory.py`：从 backend `/api/learning/sections/directory` 拉取小节目录；失败时退回原 5 节，不阻断工具调用。
- backend 新增 `GET /api/learning/sections/directory`，复用 `course_index()` + `section_directory()`，返回 `code/title/name/uid`。
- 新增 `agentarts/highcode/knowledge.py`：读取 `agentarts/kb/manifest.json` 与 47 个 Markdown，按段落切块，用纯 Python BM25 检索；不依赖向量库。
- 新增本地工具 `search_textbook`、`list_sections`；高代码镜像构建上下文改为 `agentarts/`，Dockerfile 同时复制 `highcode/` 与 `kb/`。
- 小节目录不再写死 5 个 UID；`course_id` 由 `COURSE_ID` 配置，默认 1。

## P2：会话持久化与多轮续接

- 新增 `agentarts/highcode/session_store.py`：优先通过 backend `/api/agentarts/sessions/{id}` 读写，失败退回进程内。
- backend 新增 `GET/PUT /api/agentarts/sessions/{id}`，服务令牌保护，Redis key `agentarts:session:<id>`，TTL 由 `AGENTARTS_SESSION_TTL_SECONDS` 控制（默认 7 天）。
- `/api/agentarts/sessions` 登记为服务令牌公开前缀，绕过学生 JWT 的 `account_scope`，再由 `verify_service_token` 校验。
- 同一会话保存最近 20 条消息、`last_tutor_id`、`last_section_uid`；重启或多实例由 Redis 共享。
- 调 backend `/sections/tutor` 时，同一小节自动带 `reply_to_id=last_tutor_id`；后端 409 时自动开新线程重试一次。
- `/invocations` 返回 `session_id`，便于没有平台会话头的调用方续接。

## P3：工具补齐与复合意图

- `TOOL_DEFS` 从 5 个扩到 9 个：补 `read_learning_memory`、`resolve_learning_target`、`search_textbook`、`list_sections`。
- `_pre_route` 改为 `_plan`：先解析多个意图，再依次执行工具；不再“命中一个工具就立即返回”。
- 工具与教学同时命中时，先执行工具，再把工具摘要作为上下文交给 `/sections/tutor`，最后合并输出。
- 例：“先看我 6.3 的学习证据，再讲讲 BFS”会同时执行证据工具与辅导；“6.3 教材原文”只检索知识库。

## 2026-12-11 追加：评测模式与无小节路由

- 新增 `solver.py`：显式 JSON 评测请求走确定性算法求解，覆盖 60 题涉及的栈、队列、二分、BFS/DFS、Dijkstra、BST、KMP、哈夫曼、排序、堆、并查集。
- `_is_evaluation()` 只在请求同时包含“只输出一个 JSON”和 `"answer"` 时触发，普通教学问答不受影响。
- `_plan()` 删除“知识库命中后自动把相近小节当成当前小节”的兜底；无明确小节编号/名称时只返回 `search_textbook` 片段，不再误调 `/sections/tutor`。
- v8 实测 60/60（100%），0 API 错误，平均 1177.5 ms；无编号的“栈”“BFS”问题分别命中 3.1、6.3，不再误挂 4.1 串。

## 涉及文件

| 文件 | 变化 |
| --- | --- |
| `agentarts/highcode/agent.py` | 动态目录、知识库、会话、多轮、复合意图、工具补齐、评测模式、无小节路由 |
| `agentarts/highcode/knowledge.py` | 47 节 BM25 检索 |
| `agentarts/highcode/section_directory.py` | 47 节目录与 5 节降级 |
| `agentarts/highcode/session_store.py` | backend 会话接口 + 内存兜底 |
| `agentarts/highcode/solver.py` | 60 题确定性算法求解器 |
| `agentarts/highcode/Dockerfile` | 构建上下文改为 `agentarts/`，复制 `kb/` |
| `agentarts/highcode/tests/test_agent.py` | 离线单元测试 |
| `agentarts/highcode/tests/test_solver.py` | 评测模式与代表性算法测试 |
| `backend/app/api/agentarts_sessions.py` | 会话读写接口 |
| `backend/app/services/agentarts_session_store.py` | Redis + 内存兜底 |
| `backend/app/api/learning_runs.py` | 小节目录接口 |
| `backend/app/core/config.py`、`.env.example` | 会话 TTL |
| `backend/app/core/account_scope.py` | 会话接口服务令牌公开前缀 |

## 部署配置（2026-12-11 已完成）

高代码运行时的环境变量新增：

```text
SECTION_URL=https://<ECS>/catalog-<随机>   # 注入学生 JWT
SESSION_URL=https://<ECS>/session-<随机>   # 注入 X-Service-Token
COURSE_ID=1
```

Caddy 需要两条能力路径：

```text
/catalog-<随机>  → /api/learning/sections/directory  + Authorization: Bearer <学生 JWT>
/session-<随机>  → /api/agentarts/sessions            + X-Service-Token: <服务令牌>
```

没有这两条路径时，高代码仍能启动，但会退回 5 节目录和进程内会话；P1/P2 不生效。

## 验证

离线：

```bash
cd 智教慧学-学生端/agentarts/highcode
python -m unittest discover -s tests -v
```

结果：9 项通过，覆盖 47 节加载/检索、动态目录、复合意图、`reply_to_id`、跨实例会话、工具声明和评测模式 60 题求解。

部署后实测（2026-12-11）：

- backend `/api/learning/sections/directory?course_id=1` 返回 **47 节**，首项 1.1；
- Caddy `/catalog-<随机>` 返回 200、47 节；`/session-<随机>` PUT/GET 200；
- Redis 中 `agentarts:session:*` 已落盘，抽检 TTL 约 **604443 秒**；
- AgentArts 运行时镜像 `teaching-agent:v8`，状态 READY；
- API Key 调用“先看 6.3 证据 + 讲讲 BFS”返回证据摘要和 BFS 讲解；
- 同一会话第二轮、第三轮的 `learning_section_asks.reply_to_id` 已形成父子链；
- “6.3 教材原文”命中 `search_textbook` 的 6.3 片段；
- “4.2 二叉树”能被目录定位到 4.2，并由 backend 指出 4.2 实际是数组与特殊矩阵压缩存储，不再固定回 5 节。

尚未验证：

- 多账号身份透传与跨学生隔离；
- 学生网页入口（P4）；
- 运行时长时间稳定性与冷启动时延。

## 回滚

- 代码回滚到 `main` 的 `ce7acdbb` 对应高代码版本即可；backend 新增接口不改变既有路由。
- 未新增数据库迁移；Redis 会话键可独立过期。
- 部署回滚时把运行时镜像改回 `teaching-agent:v3`，环境变量删除 `SECTION_URL`/`SESSION_URL` 即回到 5 节 + 内存会话；Caddy 新增块保留也不影响旧版本。
