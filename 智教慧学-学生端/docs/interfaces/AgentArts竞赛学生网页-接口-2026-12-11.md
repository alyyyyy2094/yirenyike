# AgentArts 竞赛学生网页接口

> 类型：接口 | 状态：工作台直迁，旧高代码接口已退场 | 创建：2026-12-11 | 更新：2026-12-13 | 负责人：项目维护者
> 关联：[计划](../plans/一人一课-AgentArts竞赛学生网页与可下线入口-计划-2026-12-11.md)、[正式任务全编排计划](../plans/一人一课-AgentArts正式任务全编排-计划-2026-12-12.md)、[高代码改造](../engineering/AgentArts-P1-P3改造-2026-12-11.md)、[验收](../verification/AgentArts竞赛学生网页验收-2026-12-11.md)
> 边界：比赛演示专用入口；判分、掌握度、SM-2、任务账本和正式学习结论仍只由 backend `LearningWriteEntry` 写入。

## 工作台直迁接口（2026-12-12）

- 竞赛页 `/student/chat/agentarts` 使用原 `LearningWorkspace`。对话请求改用 `/api/agentarts/workspace/runtime/<原接口后缀>`，学习任务、检查点变式和绘图意图的写请求走同前缀的 `POST actions/<原 learning 后缀>`，按学生接口白名单转发。任务详情、题目和回执读取继续使用业务接口。
- 代理支持 `GET`、`POST`、`PATCH`、`DELETE`，保留教学运行时的参数、JSON、状态、SSE 和事件游标。业务合同沿用 `/api/learning/workspace/runtime/*`。代理的 4 个方法在动态响应基线中登记，用于透传多种 JSON 与 SSE。
- 常驻后端验证学生登录，生成 90 秒、限定工作台用途的委托，再持运行时 Key 调用 `POST /invocations`。云端先验证委托，再交给原 FastAPI 路由鉴权、读取和写入。浏览器使用本人登录，正式任务也沿用原学生身份。
- v21 聊天、会话和任务桥均已删除。旧网页收到网关 410 后应刷新。见[直迁部署](../../部署指南.md#agentarts-工作台直迁2026-12-12)。

### 执行链路

- 两入口的 `GET turns/{turn_id}/trace` 仅允许本人读取未删除回合。返回回合号、受理位置、状态、按时间排列的执行步骤。步骤含执行号、站点、动作、结果及可选用时、路由方式。历史缺失位置返回空值，页面不按所在入口推断。只返回调用摘要，排除输入、模型原文和凭据。
- 云端和常驻端分别领取本端回合。云端过期或未启动时，常驻端以单独用途、绑定学生与任务号的 90 秒签名向云端委托恢复。浏览器无权直接请求 `_recover`。签名验证后仍检查数据库归属、状态和租约。自动诊断继承执行端并关联源回合。
- 站点描述工作台和学习 Agent 的执行位置。模型推理由模型供应商完成。规则、缓存和工具步骤都可能无模型调用。任务区独立写请求沿用原回执，不虚构对话回合号。

以下仅为历史记录，旧接口和部署配置已失效。

## 架构

```text
浏览器 /student/chat/agentarts
  → frontend api /api/agentarts/chat（学生 JWT）
  → backend agentarts_chat
  → AgentArts 高代码运行时（服务端 API Key）
  → backend /api/internal/agentarts/workbench/*（服务令牌 + 演示学生）
  → LearningWriteEntry / LearningRunService / 辅导与诊断服务
  → MCP / ECS 教学程序（只读证据与教材）
```

AgentArts 调用地址、API Key 与工作台桥令牌只存在 backend `.env` 和运行时环境变量；浏览器不接触云凭据或服务令牌。

## 开关

前后端默认关闭，必须同时开启：

```text
# backend .env
AGENTARTS_DEMO_ENABLED=false
AGENTARTS_INVOKE_URL=
AGENTARTS_API_KEY=
AGENTARTS_RUNTIME_NAME=yirenyike-highcode
AGENTARTS_RUNTIME_IMAGE=teaching-agent:v21
AGENTARTS_TIMEOUT_SECONDS=120

# 正式任务桥（默认关闭）
AGENTARTS_WORKBENCH_ENABLED=false
AGENTARTS_DEMO_STUDENT_ID=0

# frontend .env.local
VITE_AGENTARTS_DEMO_ENABLED=false
```

关闭时 backend 返回 404，前端不注册路由和菜单；直接访问 `/student/chat/agentarts` 落到 404 页。

## POST /api/agentarts/chat

请求（学生 JWT，客户端不得传学生 ID）：

```json
{
  "message": "读取我 6.3 的学习证据",
  "session_id": "demo-1"
}
```

- `message`：1～2000 字符，去除首尾空白后不能为空。
- `session_id`：可选，1～48 字符，仅允许 `A-Za-z0-9._:-`；缺省时后端生成。
- 后端把会话映射为 `web-u<学生ID>-<session_id>` 后再发给运行时；不同账号即使传同一会话名也不会共用上游历史。
- 请求体严格禁止额外字段（包括 `student_id`）。

响应：

```json
{
  "response": "……",
  "status": "success",
  "tool_calls": [
    {"name": "read_learning_evidence", "error": false}
  ],
  "session_id": "demo-1",
  "runtime": {
    "name": "yirenyike-highcode",
    "image": "teaching-agent:v21"
  },
  "sources": ["6.3 图的遍历"],
  "actions": [
    {
      "kind": "learning_task",
      "run_id": "run-1",
      "goal": "练习 6.3 BFS",
      "status": "active",
      "label": "查看当前题目",
      "activity_id": "activity-1"
    }
  ],
  "visual": {
    "kind": "graph",
    "nodes": ["A", "B", "C", "D", "E"],
    "edges": [
      {"source": "A", "target": "B", "weight": null},
      {"source": "A", "target": "C", "weight": null},
      {"source": "B", "target": "D", "weight": null},
      {"source": "C", "target": "E", "weight": null}
    ],
    "active": ["A", "B", "C", "D", "E"],
    "directed": false,
    "label": "BFS 演算",
    "caption": "BFS 访问顺序：A → B → C → D → E"
  }
}
```

- `response`：运行时回答原文，前端用安全 Markdown 渲染（原始 HTML 转义、外链限制为 http/https/mailto）。
- `tool_calls`：只保留工具名与是否报错；不返回工具参数或工具原始结果。
- `sources`：从证据、教材检索、外部资料、练习结果和辅导引用中提取的短标题，最多 8 条。
- `actions`：正式任务动作，最多 3 条；包含任务 ID、目标、状态、动作标签和当前活动 ID，页面可切到“教学任务”页签打开。
- `visual`：可选结构渲染载荷，支持 `kind=graph`（BFS/DFS/最短路径/并查集森林）、`kind=tree`（二叉树/AVL/哈夫曼/多叉树，`multiway` 区分）、`kind=sequence`（栈/循环队列/链表/排序/折半）、`kind=table`（KMP/B 树/B+ 树/多路归并/置换选择/败者树）、`kind=hash`（散列桶链）和 `kind=matrix`（稀疏矩阵网格）。图节点最多 20、边最多 40；树节点最多 15、边最多 20；序列最多 16 项、指针最多 4 个；表格最多 12×12；散列最多 16 桶×8 键；矩阵最多 12×12；只接受结构数据和短标签，不接受任意 SVG/HTML 或脚本。
- `visual_frames`：与 `visual` 同结构的逐步帧列表，最多 16 帧；`visual` 是最后一帧，页面用播放器显示“上一步/播放/下一步/进度条/第 n / N 步”。没有多步时退化为单帧。
- `runtime`：运行详情展示用，不包含模型、令牌或平台私有信息。
- 运行时返回非 `success`、空回答或无法解析的载荷时，代理返回 502，不当作成功。

## 正式任务内部桥

仅 highcode 运行时使用，浏览器不可达：

```text
GET    /api/internal/agentarts/workbench/catalogs
GET    /api/internal/agentarts/workbench/runs
GET    /api/internal/agentarts/workbench/current
GET    /api/internal/agentarts/workbench/runs/{run_id}
POST   /api/internal/agentarts/workbench/runs
DELETE /api/internal/agentarts/workbench/runs/{run_id}
POST   /api/internal/agentarts/workbench/runs/{run_id}/commands
POST   /api/internal/agentarts/workbench/current/commands

POST   /api/internal/agentarts/workbench/runs/{run_id}/enter
POST   /api/internal/agentarts/workbench/current/enter
POST   /api/internal/agentarts/workbench/runs/{run_id}/acknowledge
POST   /api/internal/agentarts/workbench/current/acknowledge
POST   /api/internal/agentarts/workbench/runs/{run_id}/answer
POST   /api/internal/agentarts/workbench/current/answer
POST   /api/internal/agentarts/workbench/runs/{run_id}/hint
POST   /api/internal/agentarts/workbench/current/hint
POST   /api/internal/agentarts/workbench/runs/{run_id}/warmup
POST   /api/internal/agentarts/workbench/runs/{run_id}/tutor
POST   /api/internal/agentarts/workbench/current/tutor
POST   /api/internal/agentarts/workbench/runs/{run_id}/diagnose
POST   /api/internal/agentarts/workbench/current/diagnose
POST   /api/internal/agentarts/workbench/runs/{run_id}/retry-practice
POST   /api/internal/agentarts/workbench/current/retry-practice
POST   /api/internal/agentarts/workbench/runs/{run_id}/replace
POST   /api/internal/agentarts/workbench/current/replace
POST   /api/internal/agentarts/workbench/runs/{run_id}/recover
POST   /api/internal/agentarts/workbench/current/recover

GET    /api/internal/agentarts/workbench/attempts/{attempt_id}/result
GET    /api/internal/agentarts/workbench/attempts/{attempt_id}/diagnosis
POST   /api/internal/agentarts/workbench/diagnoses/{diagnosis_id}/checks
```

公网复用现有 Caddy `/session-<随机>` 能力路径：`/session-<随机>/workbench/*` 重写到
`/api/agentarts/sessions/workbench/*`，不需要新增 Caddy 入口。

- 鉴权：`X-Service-Token` + `X-Student-ID`；学生必须等于 `AGENTARTS_DEMO_STUDENT_ID`。
- `POST /runs` 复用 `LearningWriteEntry.create_run`，要求 `scope=node:<section_uid>`、`scope_confirmed=true`、`minutes>=10`。
- `POST /runs/{id}/commands` 复用 `LearningWriteEntry.control_run`；`confirm` 未传 `decision_id` 时由桥从当前提案补齐。
- 进入活动、完成阅读、热身、提交、提示、补练、换题和恢复分别复用 `LearningWriteEntry` 的对应方法；辅导复用 `LearningTutoringService`，诊断复用 `LearningDiagnosisService`。
- `/current/*` 在最近一条 `active/paused/awaiting_confirmation` 任务上操作；没有当前任务时 404。`/runs/{id}/*` 保留显式任务 ID。
- `POST /current/answer` 只接受学生明确给出的答案；判分、掌握度、SM-2 和学习账本由 backend 在同一事务写入口完成。
- 返回投影任务、活动、回执、判分说明、诊断摘要和辅导短来源；不返回题目答案键、数据库连接、JWT 或模型密钥。
- 开关：`AGENTARTS_WORKBENCH_ENABLED` 默认关闭；关闭时 404，未配置演示学生时 503。
- 线上部署：`teaching-agent:v21` 已部署并更新运行时环境变量 `WORKBENCH_URL`/`WORKBENCH_TOKEN`/`STUDENT_ID`；v10 保留回滚。

## 上游错误映射

| 上游情况 | backend 返回 | 页面文案 |
| --- | --- | --- |
| 运行时 401/403 | 502 | 运行时鉴权失败；这是服务端演示配置问题 |
| 运行时 404 | 502 | 调用地址不存在；请检查演示配置 |
| 运行时 429 | 503 | 运行时当前繁忙，请稍后重试 |
| 运行时 5xx | 503 | 运行时暂不可用（可能休眠或启动中） |
| 连接超时 | 504 | 运行时响应超时；实例可能正在冷启动 |
| 连接失败 | 503 | 运行时暂不可达 |
| 返回非 JSON / 超大 / 非 success | 502 | 返回异常或未完成回答 |

上游 401/403 不原样透传，避免学生前端把它当作自己的 JWT 失效而退出登录。

## 前端入口

- 路由：`/student/chat/agentarts`，仅在 `VITE_AGENTARTS_DEMO_ENABLED=true` 时注册。
- 菜单：学生端“更多工具 → 学习工具 → AgentArts 竞赛版”，同一开关控制。
- 页面有两个页签：
  - **教学任务**：复用 `LearningWorkspace`，提供与 `/student/plan` 一致的目标确认、任务、活动、练习提交、诊断、回执和历史；正式写入仍走原 backend P3/P4；
  - **AgentArts 对话**：页面顶部显示课程、演示学生和 AgentArts 标识；每条回答展示工具、来源和“本次回答由 AgentArts 提供”；对话可直接创建、确认、进入、提示、诊断、补练和提交学生明确给出的答案。
- 运行详情抽屉展示运行时、镜像、状态、工具名、会话、来源和耗时；不展示思维链、系统提示词、令牌或完整后端载荷。
- 固定四问：6.3 证据、BFS 演算、证据 + 辅导复合意图、6.3 教材原文；另提供四个正式任务快捷问题：创建、确认、进入、提示。
- 页面动作按钮按 `label` 显示“查看待确认安排 / 查看当前题目 / 查看当前活动 / 查看任务回执 / 打开教学任务”，点击只切到“教学任务”页签，不直接写库。

## 高代码工具

正式任务相关工具：

```text
start_learning_task
read_learning_task（run_id 可空，空时读当前任务）
list_learning_tasks
control_learning_task（confirm/pause/resume/end）
enter_learning_activity
acknowledge_learning_activity
answer_learning_activity
hint_learning_activity
tutor_learning_task
diagnose_learning_task
retry_learning_activity
warmup_learning_activity
replace_learning_activity
recover_learning_task
delete_learning_task
```

系统提示词要求：创建任务后必须让学生看到安排并明确说“确认并开始”；只有学生明确说出答案时才提交；不替学生作答或猜测答案。

`simulate_example` 的 `graph`/`diagram`/`steps` 会投影为 `visual`：
- 图：BFS/DFS/最短路径/并查集森林，页面用 `GraphDiagram`；
- 树：二叉树遍历/AVL/哈夫曼，页面用 `LearningTree`；B/B+ 树和广义表用 `multiway=true`，页面用 `AgentArtsTree`；
- 序列：栈/循环队列/链表/快速排序/归并/折半，页面用 `AgentArtsSequence`；
- 表格：KMP next、多路归并、置换选择、败者树，页面用 `AgentArtsTable`；
- 散列：桶链，页面用 `AgentArtsHash`；
- 矩阵：稀疏矩阵网格，页面用 `AgentArtsMatrix`。

图示只包含结构、索引、访问顺序和短标签，不执行任意 SVG/HTML。highcode 对栈、循环队列、二叉树、KMP、Dijkstra、排序、链表、折半、AVL、B/B+ 树、散列、稀疏矩阵、广义表、多路归并、置换选择、败者树和并查集有确定性解析，即使运行时没有模型 Key 也能画图。每个步级算例同时返回 `visual_frames`，页面可逐步播放；`visual` 保留为最后一帧兼容单图消费方。

## 下线步骤

1. 关闭 `VITE_AGENTARTS_DEMO_ENABLED` 并重新构建前端，隐藏路由和菜单；
2. 关闭 `AGENTARTS_DEMO_ENABLED` 并重启 backend，`/api/agentarts/chat` 返回 404；
3. 删除或停用 AgentArts 运行时；
4. 撤销运行时 API Key；
5. 清理 Caddy 的 `/catalog-<随机>`、`/session-<随机>`（如不再使用）；
6. 清理 Redis `agentarts:session:*`；
7. 按演示学生/时间窗清理 `learning_section_asks` 等演示记录；
8. 保留代码 tag、截图、视频和文档；
9. 在 `docs/STATUS.md` 标记“竞赛入口已下线”。

## 边界

- 高代码运行时的工具身份由部署侧注入的演示学生令牌决定；本入口只做登录学生校验和会话命名空间隔离，不实现运行时侧多账号隔离。
- 正式任务由 highcode 编排，但判分、掌握度、SM-2、任务状态和复习排期仍由 backend `LearningWriteEntry` 写入；highcode 不直连数据库。
- 对话内提交会真实写入演示学生的作答、掌握度和 SM-2；验收时应使用测试任务并及时结束/删除，记录清理情况。
- 运行时休眠、冷启动、ECS 开关机和 IP 证书时效仍按 AgentArts 部署记录管理。
