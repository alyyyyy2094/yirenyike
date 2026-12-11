# AgentArts 竞赛学生网页验收

> 类型：验收 | 状态：工程实现 + 本机真实正式任务全链路通过；ECS v11 与生产回滚待验 | 创建：2026-12-11 | 更新：2026-12-12 | 负责人：项目维护者
> 关联：[竞赛网页计划](../plans/一人一课-AgentArts竞赛学生网页与可下线入口-计划-2026-12-11.md)、[工作台能力迁移计划](../plans/一人一课-AgentArts工作台能力迁移-计划-2026-12-11.md)、[正式任务全编排计划](../plans/一人一课-AgentArts正式任务全编排-计划-2026-12-12.md)、[接口](../interfaces/AgentArts竞赛学生网页-接口-2026-12-11.md)
> 边界：本记录证明本机页面、代理、开关、完整工作台页签、真实 AgentArts 四问、本机正式任务全生命周期，以及 ECS v10 运行时/正式任务桥/Caddy 静态前端链路；未在 ECS 验证 v11 对话内提交、多账号运行时隔离、生产回滚和下线演练，不代表可长期无人运维。

## 结论

计划中的 P1～P3 已完成，并追加“完整工作台进入竞赛页”：

- 后端 `/api/agentarts/chat`：学生 JWT、服务端运行时地址/API Key、会话命名空间、字段白名单和错误映射；
- 前端 `/student/chat/agentarts`：两个页签，**教学任务**复用完整 `LearningWorkspace`，**AgentArts 对话**保留四问、工具/来源和运行详情；
- 正式任务可由 highcode 在对话内创建、确认、进入、提示、诊断、补练和提交学生明确给出的答案；判分、掌握度、SM-2 或任务账本仍由原 backend `LearningWriteEntry` 执行；
- 内部桥已扩展为完整生命周期；本机真实执行“创建 6.3 任务 → 确认 → 进入阅读 → 完成阅读 → 进入练习 → 提示 → 提交 → 诊断 → 结束 → 删除”通过；
- ECS 已部署 `teaching-agent:v10`、正式任务桥和 Caddy 静态前端；v11 全编排镜像与运行时待部署；
- 前后端开关默认关闭；原 `Chat.vue`、`useChat` 和 `/student/plan` 未改。

## 交付文件

| 文件 | 作用 |
| --- | --- |
| `backend/app/api/agentarts_chat.py` | 学生 JWT 校验、运行时转发、会话命名空间、字段白名单、来源投影与错误映射 |
| `backend/tests/test_agentarts_chat.py` | 鉴权、会话隔离、白名单、开关、配置缺失、上游 401/403/404/429/5xx、超时、断连、非法载荷与来源去重 |
| `frontend/src/api/agentarts.ts` | 开关解析、会话名、请求与可读错误 |
| `backend/app/api/agentarts_workbench.py` | 服务令牌 + 演示学生白名单；完整任务生命周期（创建/确认/进入/完成阅读/提交/提示/辅导/诊断/补练/结束/删除），复用 `LearningWriteEntry` 与既有服务 |
| `backend/tests/test_agentarts_workbench.py` | 服务令牌、学生白名单、开关、字段投影、确认补 decision_id、进入/提交/提示/诊断/完成阅读、写入口复用与额外字段拒绝 |
| `agentarts/highcode/workbench_client.py` | 高代码运行时调 backend 正式任务桥 |
| `agentarts/highcode/tests/test_agent.py` | 正式任务工具、动作投影、服务令牌/学生头与既有工具回归 |
| `frontend/src/pages/student/AgentArtsWorkbench.vue` | 竞赛页外壳：“教学任务 / AgentArts 对话”两个页签 |
| `frontend/src/features/learning-runs/workspaceRoute.ts` | 工作台内部导航落点；任务打开/目标确认等留在当前入口，不跳回 `/student/plan` |
| `frontend/src/pages/student/AgentArtsChat.vue` | AgentArts 对话页、四问、工具/来源、运行详情抽屉 |
| `frontend/src/pages/student/agentartsDemo.ts` | 页面状态与运行详情投影的纯函数 |
| `frontend/src/api/__tests__/agentarts.spec.ts`、`frontend/src/pages/student/__tests__/agentartsDemo.spec.ts` | 开关、会话、错误文案、白名单与运行详情测试 |
| `frontend/src/router/paths.ts`、`router/index.ts`、`layouts/studentNavigation.ts` | `/student/chat/agentarts` 与菜单入口；关闭时不注册 |
| `backend/app/main.py`、`backend/app/core/config.py`、`.env.example`、`frontend/.env.example` | 注册代理与前后端开关/运行时配置 |
| `backend/app/schemas/learning_entry_out.py`、`backend/app/api/learning_runs.py`、`response_model_baseline.json` | 补齐 `/api/learning/sections/directory` 响应模型，恢复契约闸门 |
| `frontend/src/types/api-generated.ts` | 由 backend OpenAPI 重新生成 |

## 验证结果（2026-12-12，本机）

| 项目 | 命令/范围 | 结果 |
| --- | --- | --- |
| 后端代理与错误语义 | `pytest tests/test_agentarts_chat.py` | **18 passed** |
| 正式任务桥 | `pytest tests/test_agentarts_workbench.py` | **10 passed** |
| 高代码工具与客户端 | `python -m unittest discover -s tests` | **13 passed** |
| 后端契约与目录模型 | 代理 + 桥 + 学习任务契约 + OpenAPI 导出器 | 合计 **35 passed** |
| backend 导入冒烟 | `python -c "import app.main"` | `import ok` |
| OpenAPI/TS 漂移 | `tools/export_openapi.py --check` | `contract types up to date` |
| 响应模型闸门 | `tools/audit_response_models.py --check` | `216/312 modeled`，无新增缺失 |
| 前端全量单测 | `npm run test` | **56 文件 / 399 passed** |
| 前端类型检查 | `npx vue-tsc --noEmit` | 通过 |
| 前端生产构建（显式开启） | `VITE_AGENTARTS_DEMO_ENABLED=true npm run build` | 通过 |
| backend `/ready` | 本机 Docker + backend + AI | `ready`，迁移 060，AI ok |
| 工作台页签 | 打开任务历史并进入一个已完成任务 | 读取到 2 个已完成任务；进入 8.5 归并排序后 URL 保持 `/student/chat/agentarts?task=...`，完整任务/步骤/8/8 进度正常 |
| 正式任务桥真实本机（旧） | bridge `POST /runs` → `POST commands end` → `DELETE` | 6.3 任务创建为 `awaiting_confirmation`，结束后 `ended`，删除 200；测试任务已清理 |
| 正式任务桥真实本机（全生命周期） | `test_agentarts_bridge_full.py` | 创建 `awaiting_confirmation` → 确认 `active` → 进入阅读 → 完成阅读 → 进入练习 → 提示 → 提交 `correct=true` → 诊断请求 → 结束 `ended` → 删除 200；测试学生 214，任务已清理 |
| highcode 工具真实本机 | `test_agentarts_tools_full.py`（不调用云端模型） | 9 个连续对话步骤全部成功：创建、确认、进入、读完、进入练习、提示、提交、诊断、结束；动作标签随状态变化 |
| ECS 运行时 | AgentArts `yirenyike-highcode` | 镜像 `teaching-agent:v10`，版本 `v10`，状态 READY；v11 待部署 |
| ECS 后端桥 | `/session-<随机>/workbench/runs` | 401 缺学生头、405 无 GET 路由符合预期；带 `X-Student-ID:66` 可读任务 |
| ECS 前端 | Caddy 静态页 + `/api/*` 代理 | `/` 与 `/student/chat/agentarts` 返回 SPA，`/health` 200，`/api/learning/catalogs` 403 |
| ECS 全链路（v10） | 页面 AgentArts 输入“开始学习 6.3 图的遍历 BFS” | 创建任务并出现“打开教学任务”；点击后切到“教学任务”，打开待确认安排并显示“确认并开始” |
| AgentArts 四问 | 本机页面 + 真实运行时 | 4/4 有回答、工具和来源 |

### 真实四问明细

| 问题 | 工具/来源 | 结果 |
| --- | --- | --- |
| 读取我 6.3 的学习证据 | `read_learning_evidence`；来源 6.3 图的遍历 | 掌握度 1.16、作答 9、错题 7、待复习 6；约 1.58 秒 |
| 用 BFS 演算 A—B、A—C、B—D、C—E | `simulate_example` | 返回 A→B→C→D→E 的完整队列步骤；约 243 ms |
| 先看 6.3 证据，再讲讲 BFS | `read_learning_evidence`；来源 6.3 图的遍历 | 证据摘要 + BFS 讲解 + 检查题；约 3.68 秒 |
| 6.3 教材原文里 BFS 用什么数据结构 | `find_reference` + `search_textbook` | 返回教材片段和多条来源；约 222 ms |

## 计划验收对照

| 计划验收项 | 状态 | 证据/边界 |
| --- | --- | --- |
| 开启开关：页面可打开，4 个固定问题均有回答；每个回答可看到工具/来源 | 本机通过 | 真实运行时四问 4/4；工具、来源和运行详情均展示 |
| 关闭开关：菜单和路由不可见，原工作台聊天/练习/任务页面回归通过 | 工程通过 | 前端开关测试 + 全量 398 项 + 类型/构建通过；未做浏览器逐页回归 |
| 直接访问 `/student/chat/agentarts`，关闭状态返回 404/重定向，不出现空白页 | 工程通过 | 关闭时路由不注册，落到既有 404 |
| 浏览器 Network 不存在 AgentArts API Key、学生 JWT 以外的云凭据 | 工程通过 | 页面只请求 `/api/agentarts/chat`；后端测试断言响应不含 API Key；未抓真实浏览器 Network |
| backend 代理 401/403/超时/空响应有明确错误，不把错误当成功 | 工程通过 | 18 项代理测试覆盖；上游 401/403 映射为 502，避免前端登出 |
| 原 `Chat.vue` 与 `useChat` 无行为变化；原前端测试、类型检查、生产构建通过 | 工程通过 | 未改原聊天文件；前端全量 398 项、`vue-tsc`、构建通过 |
| 正式任务在学习工作台内可用 | 本机通过 | “教学任务”页签复用 `LearningWorkspace`，任务历史读取正常；进入已完成任务后 URL 仍为 `/student/chat/agentarts?task=...`，未新建/提交正式任务 |
| AgentArts 对话创建正式任务 | ECS 演示环境通过 | 高代码 v10 创建 6.3 任务并返回动作；点击“打开教学任务”后 ECS 工作台打开同一任务并显示“确认并开始” |
| AgentArts 对话执行正式任务 | 本机通过，ECS v11 待验 | highcode 9 步真实调用：确认、进入阅读、完成阅读、进入练习、提示、提交、诊断、结束全部成功；动作标签随状态变化 |
| 下线演练：关开关 + 停路由/代理后，原程序仍可登录、聊天、练习 | 未执行 | 已验证默认关闭构建；停运行时、Caddy/Redis/演示数据清理需在演示环境按接口文档执行 |

## 未验证与风险

- **ECS v11 未部署**：本机已用 `teaching-agent` 源码和真实 backend 桥完成全生命周期；ECS 仍是 v10，尚未在云上验证对话内确认、提交和诊断。
- **提交会真实写入学习账本**：本机全链路使用测试学生 214 并删除任务；ECS 演示学生 66 若提交会写掌握度和 SM-2，验收前应使用测试任务并记录清理。
- **诊断模型依赖 AI 服务**：本机诊断请求返回 `failed`（模型服务未就绪时），桥和回执仍正常；不能把“诊断失败”当作前端成功。
- **单学生限制**：正式任务桥只允许 `AGENTARTS_DEMO_STUDENT_ID` 指定的演示学生；运行时的 MCP/辅导身份仍由部署侧令牌决定，不实现运行时侧多账号隔离。
- **生产回滚/长期稳定性未验**：未做 Caddy 回滚、运行时 v10 回退、ECS 重启、IP 证书续期、计费关机和长时间运行试验。
- **真实浏览器 Network 未抓取**：四问和正式任务动作已通过页面调用成功，但未逐项记录 Network 头。
- **ECS 前端为演示部署**：当前通过 Caddy 静态目录 + `docker cp` 提供 SPA，未改成可重建的镜像/volume；容器重建后需重新拷贝或补 compose volume。
- **测试任务残留**：ECS 有一条验证创建的 6.3 待确认任务；如不需要可在工作台结束并删除。

## 复跑命令

```bash
cd 智教慧学-学生端/backend
.venv/Scripts/python.exe -B -m pytest tests/test_agentarts_chat.py -q
.venv/Scripts/python.exe -B tools/export_openapi.py --check
.venv/Scripts/python.exe -B tools/audit_response_models.py --check

cd ../frontend
npm run test
npx vue-tsc --noEmit
VITE_AGENTARTS_DEMO_ENABLED=true npm run build
```
