# AgentArts 竞赛学生网页验收

> 类型：验收 | 状态：工程实现 + 本机真实运行时四问通过；生产发布待验 | 创建：2026-12-11 | 更新：2026-12-11 | 负责人：项目维护者
> 关联：[竞赛网页计划](../plans/一人一课-AgentArts竞赛学生网页与可下线入口-计划-2026-12-11.md)、[工作台能力迁移计划](../plans/一人一课-AgentArts工作台能力迁移-计划-2026-12-11.md)、[接口](../interfaces/AgentArts竞赛学生网页-接口-2026-12-11.md)
> 边界：本记录证明本机页面、代理、开关、完整工作台页签和真实 AgentArts 四问；未做多账号运行时隔离、Caddy/ECS 发布和下线演练，不代表目标生产环境已发布。

## 结论

计划中的 P1～P3 已完成，并追加“完整工作台进入竞赛页”：

- 后端 `/api/agentarts/chat`：学生 JWT、服务端运行时地址/API Key、会话命名空间、字段白名单和错误映射；
- 前端 `/student/chat/agentarts`：两个页签，**教学任务**复用完整 `LearningWorkspace`，**AgentArts 对话**保留四问、工具/来源和运行详情；
- 正式任务仍由原 backend P3/P4 与 `LearningWriteEntry` 执行，未把判分、掌握度、SM-2 或任务账本搬到云端；
- 前后端开关默认关闭；原 `Chat.vue`、`useChat` 和 `/student/plan` 未改。

## 交付文件

| 文件 | 作用 |
| --- | --- |
| `backend/app/api/agentarts_chat.py` | 学生 JWT 校验、运行时转发、会话命名空间、字段白名单、来源投影与错误映射 |
| `backend/tests/test_agentarts_chat.py` | 鉴权、会话隔离、白名单、开关、配置缺失、上游 401/403/404/429/5xx、超时、断连、非法载荷与来源去重 |
| `frontend/src/api/agentarts.ts` | 开关解析、会话名、请求与可读错误 |
| `frontend/src/pages/student/AgentArtsWorkbench.vue` | 竞赛页外壳：“教学任务 / AgentArts 对话”两个页签 |
| `frontend/src/features/learning-runs/workspaceRoute.ts` | 工作台内部导航落点；任务打开/目标确认等留在当前入口，不跳回 `/student/plan` |
| `frontend/src/pages/student/AgentArtsChat.vue` | AgentArts 对话页、四问、工具/来源、运行详情抽屉 |
| `frontend/src/pages/student/agentartsDemo.ts` | 页面状态与运行详情投影的纯函数 |
| `frontend/src/api/__tests__/agentarts.spec.ts`、`frontend/src/pages/student/__tests__/agentartsDemo.spec.ts` | 开关、会话、错误文案、白名单与运行详情测试 |
| `frontend/src/router/paths.ts`、`router/index.ts`、`layouts/studentNavigation.ts` | `/student/chat/agentarts` 与菜单入口；关闭时不注册 |
| `backend/app/main.py`、`backend/app/core/config.py`、`.env.example`、`frontend/.env.example` | 注册代理与前后端开关/运行时配置 |
| `backend/app/schemas/learning_entry_out.py`、`backend/app/api/learning_runs.py`、`response_model_baseline.json` | 补齐 `/api/learning/sections/directory` 响应模型，恢复契约闸门 |
| `frontend/src/types/api-generated.ts` | 由 backend OpenAPI 重新生成 |

## 验证结果（2026-12-11，本机）

| 项目 | 命令/范围 | 结果 |
| --- | --- | --- |
| 后端代理与错误语义 | `pytest tests/test_agentarts_chat.py` | **16 passed** |
| 后端契约与目录模型 | `pytest tests/test_learning_run_api_contract.py tests/test_export_openapi.py` | 合计 **23 passed**（含代理 16） |
| backend 导入冒烟 | `python -c "import app.main"` | `import ok` |
| OpenAPI/TS 漂移 | `tools/export_openapi.py --check` | `contract types up to date` |
| 响应模型闸门 | `tools/audit_response_models.py --check` | `156/252 modeled`，无新增缺失 |
| 前端全量单测 | `npm run test` | **56 文件 / 398 passed** |
| 前端类型检查 | `npx vue-tsc --noEmit` | 通过 |
| 前端生产构建（显式开启） | `VITE_AGENTARTS_DEMO_ENABLED=true npm run build` | 通过 |
| backend `/ready` | 本机 Docker + backend + AI | `ready`，迁移 060，AI ok |
| 工作台页签 | 打开任务历史并进入一个已完成任务 | 读取到 2 个已完成任务；进入 8.5 归并排序后 URL 保持 `/student/chat/agentarts?task=...`，完整任务/步骤/8/8 进度正常；未新建/提交正式任务，避免改动演示数据 |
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
| backend 代理 401/403/超时/空响应有明确错误，不把错误当成功 | 工程通过 | 16 项代理测试覆盖；上游 401/403 映射为 502，避免前端登出 |
| 原 `Chat.vue` 与 `useChat` 无行为变化；原前端测试、类型检查、生产构建通过 | 工程通过 | 未改原聊天文件；前端全量 398 项、`vue-tsc`、构建通过 |
| 正式任务在学习工作台内可用 | 本机通过 | “教学任务”页签复用 `LearningWorkspace`，任务历史读取正常；进入已完成任务后 URL 仍为 `/student/chat/agentarts?task=...`，未新建/提交正式任务 |
| 下线演练：关开关 + 停路由/代理后，原程序仍可登录、聊天、练习 | 未执行 | 已验证默认关闭构建；停运行时、Caddy/Redis/演示数据清理需在演示环境按接口文档执行 |

## 未验证与风险

- **正式任务尚未由 AgentArts 编排**：工作台页签调用本地 P3/P4；让 highcode 通过内部桥编排 P3/P4 与正式命令仍按[迁移计划](../plans/一人一课-AgentArts工作台能力迁移-计划-2026-12-11.md)推进。
- **单学生限制**：运行时的 MCP/辅导身份由部署侧注入的演示学生令牌决定；本入口只做登录学生校验和会话命名空间，不实现运行时侧多账号隔离。
- **未做正式任务写操作验收**：只读取任务历史，未新建任务、未提交作答，避免污染演示学生数据；需要时用专用测试账号补验。
- **生产部署未验**：前端构建到 ECS/Caddy、IP 证书续期、ECS 开关机、运行时费用和下线演练仍待演示环境执行。
- **真实浏览器 Network 未抓取**：四问已通过页面调用成功，但未逐项记录 Network 头。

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
