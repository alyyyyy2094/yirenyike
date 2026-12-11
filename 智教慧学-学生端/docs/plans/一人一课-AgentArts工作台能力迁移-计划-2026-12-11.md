# AgentArts 工作台能力迁移计划

> 类型：计划 | 状态：第一～三阶段已部署，生产回滚/多账号待验 | 创建：2026-12-11 | 更新：2026-12-11 | 负责人：项目维护者
> 关联：[竞赛学生网页计划](一人一课-AgentArts竞赛学生网页与可下线入口-计划-2026-12-11.md)、[竞赛网页接口](../interfaces/AgentArts竞赛学生网页-接口-2026-12-11.md)、[验收](../verification/AgentArts竞赛学生网页验收-2026-12-11.md)
> 定位：把完整学习工作台能力收进 AgentArts 竞赛入口；正式任务可以在这个入口创建、继续、提交和恢复，但不能把业务写权限下放到云端运行时。

## 目标

- `/student/chat/agentarts` 同时提供：
  - 完整学习工作台：目标确认、任务创建/恢复、活动卡、练习提交、诊断、回执、掌握度、SM-2、任务历史；
  - AgentArts 云端对话：证据、演算、教材检索、复合意图和运行详情；
- 正式任务的判分、掌握度、SM-2、任务账本仍只由 backend `LearningWriteEntry` 写入；
- AgentArts 高代码运行时只做编排和只读工具调用，不直接连接业务数据库；
- 比赛结束后仍可关闭开关、删除路由/代理/运行时。

## 分阶段

### 第一阶段：工作台完整进入竞赛页（已实施）

- 新增 `frontend/src/pages/student/AgentArtsWorkbench.vue`，用“教学任务 / AgentArts 对话”两个页签承载：
  - `LearningWorkspace.vue`：复用原 `/student/plan` 的完整工作台；
  - `AgentArtsChat.vue`：保留现有云端对话、四问、工具/来源和运行详情。
- 新增 `workspaceRoute.ts`：工作台内部的任务打开、目标确认、来源草稿等导航留在当前入口，从 `/student/chat/agentarts?task=...` 不会跳回 `/student/plan`。
- 路由 `/student/chat/agentarts` 从单页聊天改为工作台外壳；开关关闭时仍不注册。
- 正式任务仍调用原 backend P3/P4 接口，能力、判分、掌握度和回执与 `/student/plan` 一致。
- 边界：工作台页签不是由 AgentArts 运行时编排；AgentArts 只负责“AgentArts 对话”页签。

### 第二阶段：backend 内部工作台桥（首版已实施）

新增仅服务令牌可调用的内部接口：

```text
POST /api/internal/agentarts/workbench/runs
GET  /api/internal/agentarts/workbench/runs/{run_id}
POST /api/internal/agentarts/workbench/runs/{run_id}/commands
```

首版只开放“创建任务 / 读取任务 / 暂停恢复结束”；turn/事件流/等待恢复/作答提交仍走现有工作台 UI 与 P3/P4 接口，后续按需扩展。

要求：

- `X-Service-Token` + `X-Student-ID` 双校验；只允许 `AGENTARTS_DEMO_STUDENT_ID` 指定的演示学生；
- 复用 `LearningWriteEntry`，不复制状态机、判分或账本；
- 返回值只投影任务身份、状态、版本和步骤标题，不返回题目、答案、辅导或诊断正文；
- 不把数据库连接、JWT 密钥或模型密钥交给运行时。

高代码运行时新增：

- `workbench_client.py`：`start_task` / `read_task`；
- 工具 `start_learning_task` / `read_learning_task`；
- `actions` 返回 `{kind: learning_task, run_id, goal, status}`，页面可一键切到“教学任务”页签打开。

### 第三阶段：AgentArts 编排 P3/P4 与镜像重部署（已部署首版）

- 已推送并部署 `teaching-agent:v10`；运行时 `yirenyike-highcode` 最新版本 `v10`、状态 READY；
- ECS backend 已部署正式任务桥代码与环境变量，现有 `/session-<随机>/workbench/*` Caddy 路径可直达；
- 本机验证：AgentArts 对话创建 6.3 任务 → 返回“打开教学任务” → 切换到“教学任务”页签 → ECS 工作台显示待确认安排并给出“确认并开始”；
- 高代码运行时新增 `WORKBENCH_URL`/`WORKBENCH_TOKEN`，通过第二阶段内部接口受理 turn、读取快照、恢复等待和提交正式命令；
- 返回结构复用 `RuntimeTurnSnapshot`/`RuntimeWait`/`RuntimeEffect`，前端工作台不需要第二套渲染；
- 前端增加“AgentArts 编排”开关；关闭时退回现有 P3/P4，保证比赛现场可回滚；
- 重建并推送高代码镜像，更新运行时环境变量，保留 v8 回滚镜像。

## 为什么正式写入不下放云端

- 判分、掌握度、SM-2、任务账本和回执必须共用一个事务写入口；
- 云端运行时无法安全持有数据库凭据和多账号隔离逻辑；
- 让 highcode 直接写库会绕过账号隔离、幂等和审计，不能接受。

## 验收

- 竞赛页“教学任务”能完成与 `/student/plan` 相同的目标确认、任务、练习提交、诊断、回执恢复和历史查看；
- “AgentArts 对话”四问、工具、来源和运行详情保持通过；
- 第二阶段接口有服务令牌/学生白名单/幂等/越权测试；
- 第三阶段在本机隔离环境通过后再部署运行时；真实浏览器、多账号、冷启动、Caddy/ECS 和下线演练仍按竞赛网页验收记录补记。
