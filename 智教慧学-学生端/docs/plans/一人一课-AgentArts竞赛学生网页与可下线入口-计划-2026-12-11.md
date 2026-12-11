# AgentArts 竞赛学生网页与可下线入口

> 类型：计划 | 状态：实施前计划 | 创建：2026-12-11 | 更新：2026-12-11 | 负责人：项目维护者
> 关联：[P1～P3 改造](../engineering/AgentArts-P1-P3改造-2026-12-11.md)、[60 题评测](../verification/AgentArts-60题准确率-2026-12-11.md)、[STATUS](../STATUS.md)
> 定位：比赛演示专用的学生网页入口；不是原学习工作台的替代品，也不是长期产品入口。比赛结束后必须能整体下线，不影响原程序。

## 目标

给决赛提供一个学生视角的网页：

- 学生能连续提问，看到学情、演算、辅导和来源；
- 页面能展示“本次回答由 AgentArts 提供”和工具调用；
- 不把 AgentArts API Key 暴露到浏览器；
- 不修改原 `Chat.vue`、`useChat` 和学习任务主流程；
- 比赛结束后关闭开关、删除路由/代理/运行时即可下线。

## 不做什么

- 不重做整个学习工作台；
- 不把判分、掌握度、SM-2、任务账本搬到网页；
- 不让网页直接调用 AgentArts；
- 不展示模型思维链、系统提示词或密钥；
- 不为竞赛页面新增数据库业务表；
- 不影响原工作台默认入口和学生日常使用。

## 架构

```text
竞赛学生网页（独立路由/页面）
  → backend /api/agentarts/chat（学生 JWT）
  → AgentArts 高代码 yirenyike-highcode（服务端 API Key）
  → MCP / ECS 教学程序
```

页面只做展示与交互；身份、转发、密钥、会话映射都在 backend。

## 文件隔离

新增，不改原聊天逻辑：

| 文件 | 作用 |
| --- | --- |
| `frontend/src/pages/student/AgentArtsChat.vue` | 竞赛聊天页，复用现有消息/输入组件 |
| `frontend/src/api/agentarts.ts` | 页面到 backend 的类型化调用 |
| `backend/app/api/agentarts_chat.py` | `/api/agentarts/chat` 转发与运行详情投影 |
| `backend/tests/test_agentarts_chat.py` | 代理鉴权、会话、错误语义测试 |
| `frontend/tests/...` | 页面关键状态与开关测试（按现有前端测试方式） |

只允许这些“挂入口”改动：

- 前端路由增加 `/chat/agentarts`；
- 学生菜单增加“AgentArts 竞赛版”；
- backend `main.py` 注册新 router。

原 `Chat.vue`、`useChat`、练习页、错题页、学习任务页不改。

## 页面内容

### 主界面

- 顶部：课程名、当前演示学生、AgentArts 标识；
- 消息区：学生问题、AgentArts 回答、来源、检查题；
- 输入区：自由输入；
- 快捷问题：
  1. 读取我 6.3 的学习证据
  2. 用 BFS 演算 A—B、A—C、B—D、C—E
  3. 先看 6.3 证据，再讲讲 BFS
  4. 6.3 教材原文里 BFS 用什么数据结构

### 运行详情抽屉

每次回答后可展开：

```text
运行时：yirenyike-highcode
镜像：teaching-agent:v8
状态：success
工具：read_learning_evidence / simulate_example / search_textbook
会话：demo-1
来源：6.3 图的遍历
```

不展示模型私有推理、系统提示词、令牌或完整后端载荷。

## 后端代理

`POST /api/agentarts/chat`

请求：

```json
{"message": "读取我 6.3 的学习证据", "session_id": "demo-1"}
```

响应：

```json
{
  "response": "...",
  "status": "success",
  "tool_calls": [{"name": "read_learning_evidence"}],
  "session_id": "demo-1"
}
```

要求：

- 学生 JWT 鉴权，不接受客户端传学生 ID；
- API Key 只从 backend 环境变量读取；
- 只转发白名单字段；
- 超时、401/403、运行时休眠、AgentArts 错误分别映射为可读错误；
- 不记录完整问题/回答到普通日志。

## 开关与下线

前端：

```text
VITE_AGENTARTS_DEMO_ENABLED=false
```

后端：

```text
AGENTARTS_DEMO_ENABLED=false
```

默认关闭。只有比赛演示构建/环境显式打开。

下线顺序：

1. 关闭前端开关，隐藏路由和菜单；
2. 关闭 backend `/api/agentarts/chat`；
3. 删除/停用 AgentArts 运行时；
4. 撤销运行时 API Key；
5. 删除 Caddy 的 `/catalog-<随机>`、`/session-<随机>`（如不再使用）；
6. 清理 Redis `agentarts:session:*`；
7. 清理演示学生产生的辅导/会话记录；
8. 保留代码 tag、截图、视频和文档；
9. 在 STATUS 标记“竞赛入口已下线”。

## 数据隔离

- 竞赛期间优先使用专用演示学生，或给演示会话加明确标记；
- 页面不写掌握度、判分、任务状态；
- `/sections/tutor` 产生的 `learning_section_asks` 赛后按演示学生/时间窗清理；
- 不把竞赛演示数据混入真实学生长期学习账本。

## 实施步骤

| 阶段 | 内容 | 完成条件 |
| --- | --- | --- |
| P0 | 计划与开关设计 | 本文件、开关名、下线清单确认 |
| P1 | backend 代理 | `/api/agentarts/chat` 可调，学生 JWT 与服务端 Key 生效 |
| P2 | 页面骨架 | 独立路由/菜单，默认关闭；不影响原 Chat |
| P3 | 运行详情 | 展示工具名、来源、会话，不展示思维链/密钥 |
| P4 | 演示脚本 | 4 个固定问题可在 3～4 分钟内连续演示 |
| P5 | 部署与回滚 | 前端构建/Caddy、开关关闭回归、下线演练 |

## 验收

- 开启开关：页面可打开，4 个固定问题均有回答；每个回答可看到工具/来源。
- 关闭开关：菜单和路由不可见，原工作台聊天/练习/任务页面回归通过。
- 直接访问 `/chat/agentarts` 时，关闭状态返回 404/重定向，不出现空白页。
- 浏览器 Network 中不存在 AgentArts API Key、学生 JWT 以外的云凭据。
- backend 代理在 401/403/超时/运行时空响应时有明确错误，不把错误当成功。
- 原 `Chat.vue` 与 `useChat` 无行为变化；原前端测试、类型检查、生产构建通过。
- 下线演练：关开关 + 停路由/代理后，原程序仍可正常登录、聊天、练习。

## 风险

- 页面只是“壳”，如果运行详情不展示，评委会认为是普通网站；运行详情是必做项。
- 单学生演示仍是当前限制；多账号隔离不在本计划内，需单独改造。
- 前端部署到 ECS/Caddy 会增加运维面；决赛前先在本机/单机验证，再上云。
- 比赛结束后若不清理演示数据，会污染学生 66 的辅导记录；下线清单必须执行。

## 赛后退役

比赛结束后按“开关 → 代理 → 运行时 → Caddy → Redis → 演示数据 → 文档归档”的顺序退役。代码保留在独立分支/tag，主程序不依赖该入口。
