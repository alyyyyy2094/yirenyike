# 一人一课高代码 AgentArts 运行时

> 类型：交接 | 状态：部分实现 | 创建：2026-12-10 | 负责人：项目维护者
> 边界：只读教学 Agent；判分、掌握度、SM-2、任务和学习账本仍由 backend 负责。

## 作用

把“一人一课”的教学编排从低代码单智能体升级为可部署到 AgentArts 高代码运行时的服务。2026-12-10 已按“全量搬运”落地：

- `POST /invocations`：接收 `{"message": "..."}` 或 `{"query": "..."}`，返回 `{"response": "...", "status": "...", "tool_calls": [...]}`
- `GET /ping`：返回 `{"status": "Healthy"}`
- **确定性工具优先**：证据、BFS/DFS 演算、练习、来源、续接任务直接调真实 MCP，并按固定模板输出，不依赖模型改写步骤
- **完整 Agent 辅导**：其余教学问题走 backend `POST /api/learning/sections/tutor`，由 backend 构造来源/错题/先修/证据上下文，再委托 ECS 上完整的 `agents/learning_agent` 服务
- **会话**：按 `X-Hw-Agentarts-Session-Id` 保留最近 6 轮上下文
- 运行时本身不保存模型 Key；DeepSeek 只配置在 ECS 的完整 Agent 服务中

## 环境变量

| 变量 | 说明 |
| --- | --- |
| `MCP_URL` | 学习工作台 MCP 地址；公网能力路径或本地 `http://127.0.0.1:8010/api/learning/mcp` |
| `TUTOR_URL` | 可选；Caddy `/tutor-<随机>` 完整辅导入口（注入学生 JWT） |
| `MCP_TOKEN` | 可选；公网 Caddy 注入令牌时留空，本地直连时填学生 JWT |
| `BACKEND_URL` / `BACKEND_TOKEN` | 可选；不走 Caddy 时直连 backend `/sections/tutor` 的地址与学生 JWT |
| `MODEL_API_KEY` / `MODEL_BASE_URL` / `MODEL_NAME` | 可选；仅当既没有工具命中也没有 `TUTOR_URL` 时的本地兜底模型 |

## 本地验证

```bash
pip install -r requirements.txt
set MCP_URL=http://127.0.0.1:8010/api/learning/mcp
set MCP_TOKEN=...
set TUTOR_URL=https://<ECS 公网 IP>/tutor-<随机>
uvicorn app:app --host 127.0.0.1 --port 8091
```

```bash
curl http://127.0.0.1:8091/ping
curl -X POST http://127.0.0.1:8091/invocations ^
  -H "Content-Type: application/json" ^
  -H "X-Hw-Agentarts-Session-Id: demo-1" ^
  -d "{\"message\":\"读取我 6.3 图的遍历 的学习证据\"}"
```

## 构建 ARM64 镜像

AgentArts 运行时要求 ARM64 容器。Windows + Docker Desktop 可用 buildx 交叉构建：

```bash
docker buildx build --platform linux/arm64 ^
  -t swr.cn-southwest-2.myhuaweicloud.com/yirenyike2026/teaching-agent:v3 ^
  --push .
```

本机直接 push 到 SWR 可能被 Docker Desktop 代理断开；可把镜像 `docker save` 后传到 ECS，由 ECS 推 SWR。

## 创建高代码运行时

1. AgentArts 控制台 → 托管与运行 → 智能体运行时 → 创建运行时
2. 选择上一步推送的 ARM64 镜像，监听端口 8080
3. 环境变量填 `MCP_URL` 与 `TUTOR_URL`（两项都是 Caddy 能力路径，不含模型 Key）
4. 入站身份认证选 **API Key**（高代码运行时支持；低代码单智能体的 API Key 卡是禁用的）；创建时生成的 Key 值会保存在 DEW
5. 部署完成后在运行时基本信息页复制调用地址；用本机临时保存的 Key 调用
6. 调用脚本：`python call_agent.py "读取我 6.3 图的遍历 的学习证据"`（需设置 `AGENTARTS_INVOKE_URL`、`AGENTARTS_API_KEY`）

```bash
curl -X POST "https://<运行时域名>/runtimes/<运行时名称>/invocations" ^
  -H "Content-Type: application/json" ^
  -H "Authorization: Bearer <API_KEY>" ^
  -H "X-Hw-Agentarts-Session-Id: demo-1" ^
  -d "{\"message\":\"用 BFS 演算 A—B、A—C、B—D、C—E，从 A 出发\"}"
```

## 边界

- 只实现只读教学编排；不写业务库、不判分、不改掌握度。
- 预路由覆盖 2.3/3.2/6.3/6.4/7.2 五个小节；其他小节需在提示词或代码中补 UID。
- 完整教学辅导依赖 ECS 上的 `agents/learning_agent`（`chuma-agent:8081`）与 backend；ECS 关机时只能返回工具不可用。
- 运行时实例空闲 15 分钟会休眠，首次调用可能冷启动。
- `AGENTARTS_API_KEY` 由 DEW 托管，不写入仓库；本机临时文件保存，泄露后可在运行时访问控制中轮换。
