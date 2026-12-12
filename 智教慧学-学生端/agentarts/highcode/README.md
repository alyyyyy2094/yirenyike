# 一人一课高代码 AgentArts 运行时

> 类型：交接 | 状态：已部署 v21（正式任务全编排），v10 云上回滚 | 创建：2026-12-10 | 更新：2026-12-12 | 负责人：项目维护者
> 边界：只读教学 + 正式任务受控编排；判分、掌握度、SM-2、任务账本和作答提交仍由 backend `LearningWriteEntry` 负责。

## 作用

把“一人一课”的教学编排部署到 AgentArts 高代码运行时：

- `POST /invocations`：接收 `{"message": "..."}` 或 `{"query": "..."}`，返回
  `{"response": "...", "status": "...", "tool_calls": [...], "session_id": "...", "actions": [...]}`。
- `GET /ping`、`GET /health`：返回 `{"status": "Healthy"}`。
- **确定性工具优先**：证据、BFS/DFS 演算、练习、来源、续接任务直接调真实 MCP。
- **正式任务桥**：`start_learning_task` / `read_learning_task` / `list_learning_tasks` 调 backend 内部
  `/api/internal/agentarts/workbench`，创建/读取任务；`control_learning_task`、`enter_learning_activity`、
  `acknowledge_learning_activity`、`answer_learning_activity`、`hint_learning_activity`、
  `tutor_learning_task`、`diagnose_learning_task`、`retry_learning_activity`、`warmup_learning_activity`、
  `replace_learning_activity`、`recover_learning_task`、`delete_learning_task` 覆盖确认、进入、完成阅读、
  热身、提示、辅导、诊断、补练、换题、效果同步、删除和提交学生明确给出的答案。返回的 `actions` 可让页面切到“教学任务”页签打开对应任务。
- **完整 Agent 辅导**：其余教学问题走 backend `POST /api/learning/sections/tutor`，由 backend
  构造来源/错题/先修/证据上下文，再委托 ECS 上的完整 `agents/learning_agent`。
- **图渲染**：`simulate_example` 返回的图/树/序列/表格/散列/矩阵会投影为 `visual` 和逐帧 `visual_frames`；页面分别用 `GraphDiagram`、`LearningTree`/`AgentArtsTree`、`AgentArtsSequence`、`AgentArtsTable`、`AgentArtsHash`、`AgentArtsMatrix` 渲染，并用播放器逐步演示 BFS/DFS/最短路径/并查集、二叉树/AVL/哈夫曼/B 树/B+ 树/广义表、栈/队列/链表/排序/折半、KMP/多路归并/置换选择/败者树、散列桶链和稀疏矩阵，不执行任意 SVG/HTML。
- **47 节目录**：启动时从 backend `/api/learning/sections/directory` 拉取小节 UID；失败时退回演示 5 节。
- **47 节知识库**：镜像内带 `kb/`，用 BM25 检索原文片段；不依赖外部向量库。
- **会话持久化**：通过 backend `/api/agentarts/sessions/{id}` + Redis 保存；失败时进程内兜底。
- **多轮辅导**：同一小节把上一轮 `id` 作为 `reply_to_id` 传给 backend，最多连续 3 轮。
- **评测模式**：请求同时包含“只输出一个 JSON”和 `"answer"` 时，走 `solver.py` 的确定性算法求解，只返回 JSON；普通教学问答不受影响。
- **无小节不硬辅导**：没有明确小节编号/名称时只返回教材检索片段，不自动把相近小节当成当前小节。
- 运行时本身不保存模型 Key；DeepSeek 只配置在 ECS 的完整 Agent 服务中。

## 代码位置

```text
agentarts/highcode/
├─ app.py               # /ping、/health、/invocations
├─ agent.py             # 预路由、复合意图、工具调用、辅导、会话
├─ knowledge.py         # 47 节 Markdown 的 BM25 检索
├─ section_directory.py # 动态小节目录（47 节），失败退回 5 节
├─ session_store.py     # backend 会话接口 + 内存兜底
├─ workbench_client.py  # backend 正式任务桥客户端
├─ solver.py            # 评测模式确定性算法求解器
├─ mcp_client.py        # 最小 MCP 客户端
├─ prompts.py           # 系统提示词
├─ call_agent.py        # 调已部署运行的脚本
├─ Dockerfile
└─ tests/test_agent.py  # 离线单元测试
```

## 环境变量

| 变量 | 说明 |
| --- | --- |
| `MCP_URL` | 学习工作台 MCP 地址；公网能力路径或本地 `http://127.0.0.1:8006/api/learning/mcp` |
| `TUTOR_URL` | 可选；Caddy `/tutor-<随机>` 完整辅导入口（注入学生 JWT） |
| `MCP_TOKEN` | 可选；公网 Caddy 注入令牌时留空，本地直连时填学生 JWT |
| `BACKEND_URL` / `BACKEND_TOKEN` | 可选；不走 Caddy 时直连 backend 的地址与学生 JWT |
| `SECTION_URL` | 可选；Caddy `/catalog-<随机>`，返回 47 节目录（注入学生 JWT） |
| `SESSION_URL` | 可选；Caddy `/session-<随机>`，读写会话（注入服务令牌） |
| `SERVICE_TOKEN` | 可选；直连 backend 会话接口时的 `X-Service-Token` |
| `WORKBENCH_URL` | 可选；backend 正式任务桥。公网可复用 `https://<ECS>/session-<随机>/workbench`，本地为 `http://127.0.0.1:8006/api/internal/agentarts/workbench` |
| `WORKBENCH_TOKEN` | 可选；正式任务桥服务令牌，与 backend `SERVICE_TOKEN` 一致 |
| `STUDENT_ID` | 可选；演示学生 ID，必须与 backend `AGENTARTS_DEMO_STUDENT_ID` 一致 |
| `COURSE_ID` | 课程 ID，默认 `1` |
| `KB_DIR` | 可选；知识库目录，默认镜像内 `/app/kb`，本地自动找 `../kb` |
| `MODEL_API_KEY` / `MODEL_BASE_URL` / `MODEL_NAME` | 可选；仅当既没有工具命中也没有 `TUTOR_URL` 时的本地兜底模型 |

公网部署时，建议由 Caddy 统一注入下游令牌：

```text
/catalog-<随机>  → /api/learning/sections/directory  + Authorization: Bearer <学生 JWT>
/tutor-<随机>    → /api/learning/sections/tutor      + Authorization: Bearer <学生 JWT>
/session-<随机>  → /api/agentarts/sessions            + X-Service-Token: <服务令牌>
```

## 本地验证

```bash
pip install -r requirements.txt
set MCP_URL=http://127.0.0.1:8006/api/learning/mcp
set MCP_TOKEN=...
set TUTOR_URL=https://<ECS 公网 IP>/tutor-<随机>
set SECTION_URL=https://<ECS 公网 IP>/catalog-<随机>
set SESSION_URL=https://<ECS 公网 IP>/session-<随机>
set WORKBENCH_URL=http://127.0.0.1:8006/api/internal/agentarts/workbench
set WORKBENCH_TOKEN=...
set STUDENT_ID=66
uvicorn app:app --host 127.0.0.1 --port 8091
```

```bash
curl http://127.0.0.1:8091/ping
curl -X POST http://127.0.0.1:8091/invocations ^
  -H "Content-Type: application/json" ^
  -H "X-Hw-Agentarts-Session-Id: demo-1" ^
  -d "{\"message\":\"先看我 6.3 的学习证据，再讲讲 BFS\"}"
```

离线测试：

```bash
python -m unittest discover -s tests -v
```

## 构建 ARM64 镜像

构建上下文改为 `agentarts/`，这样镜像里会同时带入 `highcode/` 与 `kb/`：

```bash
cd 智教慧学-学生端/agentarts
docker buildx build --platform linux/arm64 \
  -f highcode/Dockerfile \
  -t swr.cn-southwest-2.myhuaweicloud.com/yirenyike2026/teaching-agent:v21 \
  --push .
```

本机直接 push 被 Docker Desktop 代理断开时，可 `docker save` 后传到 ECS，再由 ECS 推 SWR。

## 创建高代码运行时

1. AgentArts 控制台 → 托管与运行 → 智能体运行时 → 创建运行时。
2. 选择 ARM64 镜像，监听端口 8080。
3. 环境变量填 `MCP_URL`、`TUTOR_URL`、`SECTION_URL`、`SESSION_URL`；正式任务桥另填
   `WORKBENCH_URL`、`WORKBENCH_TOKEN`、`STUDENT_ID`（必须与 backend 配置一致）。
4. 入站身份认证选 **API Key**；创建时生成的 Key 保存在 DEW。
5. 部署完成后复制调用地址，用 `call_agent.py` 或 curl 调用。

```bash
curl -X POST "https://<运行时域名>/runtimes/<运行时名称>/invocations" ^
  -H "Content-Type: application/json" ^
  -H "Authorization: Bearer <API_KEY>" ^
  -H "X-Hw-Agentarts-Session-Id: demo-1" ^
  -d "{\"message\":\"用 BFS 演算 A—B、A—C、B—D、C—E，从 A 出发\"}"
```

## 边界

- 正式任务由 highcode 编排，但判分、掌握度、SM-2、任务状态和复习排期只由 backend `LearningWriteEntry` 写入；不直连业务库。
- 对话内提交会真实写入演示学生的作答、掌握度和 SM-2；验收使用测试任务并记录结束/删除。
- 创建任务后必须让学生看到安排并明确说“确认并开始”；只有学生明确给出答案时才提交，不替学生作答。
- 47 节辅导依赖 backend 的教材切片和 `section_uid`；目录接口不可用时退回 5 节。
- 完整教学辅导依赖 ECS 上的 `agents/learning_agent`；ECS 关机时只能返回工具不可用。
- 运行时实例空闲 15 分钟会休眠，首次调用可能冷启动。
- 会话接口依赖 backend + Redis；Redis 不可用时只保证单进程内会话。
- `AGENTARTS_API_KEY` 由 DEW 托管，不写入仓库；本机临时文件保存，泄露后可在运行时访问控制中轮换。
