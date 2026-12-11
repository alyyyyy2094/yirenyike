# AgentArts 竞赛学生网页验收

> 类型：验收 | 状态：工程实现通过，真实演示环境待验 | 创建：2026-12-11 | 更新：2026-12-11 | 负责人：项目维护者
> 关联：[计划](../plans/一人一课-AgentArts竞赛学生网页与可下线入口-计划-2026-12-11.md)、[接口](../interfaces/AgentArts竞赛学生网页-接口-2026-12-11.md)、[高代码改造](../engineering/AgentArts-P1-P3改造-2026-12-11.md)
> 边界：本记录只证明仓库内代理、开关、页面骨架、类型与构建；未连接真实 AgentArts 运行时，未做真实浏览器四问演示，不代表比赛环境已发布。

## 结论

计划中的 P1～P3 已完成：后端 `/api/agentarts/chat` 学生 JWT 代理、前端独立路由/菜单/聊天页、运行详情抽屉、默认关闭开关与下线说明均已落地。原 `Chat.vue`、`useChat` 和学习任务主流程未改。

## 交付文件

| 文件 | 作用 |
| --- | --- |
| `backend/app/api/agentarts_chat.py` | 学生 JWT 校验、运行时转发、会话命名空间、字段白名单、来源投影与错误映射 |
| `backend/tests/test_agentarts_chat.py` | 鉴权、会话隔离、白名单、开关、配置缺失、上游 401/403/404/429/5xx、超时、断连、非法载荷与来源去重 |
| `frontend/src/api/agentarts.ts` | 开关解析、会话名、请求与可读错误 |
| `frontend/src/pages/student/AgentArtsChat.vue` | 竞赛聊天页、四问、工具/来源、运行详情抽屉 |
| `frontend/src/pages/student/agentartsDemo.ts` | 页面状态与运行详情投影的纯函数 |
| `frontend/src/api/__tests__/agentarts.spec.ts`、`frontend/src/pages/student/__tests__/agentartsDemo.spec.ts` | 开关、会话、错误文案、白名单与运行详情测试 |
| `frontend/src/router/paths.ts`、`router/index.ts`、`layouts/studentNavigation.ts` | `/student/chat/agentarts` 与菜单入口；关闭时不注册 |
| `backend/app/main.py`、`backend/app/core/config.py`、`.env.example`、`frontend/.env.example` | 注册代理与前后端开关/运行时配置 |
| `backend/app/schemas/learning_entry_out.py`、`backend/app/api/learning_runs.py`、`response_model_baseline.json` | 顺带补齐 P1～P3 遗留的 `/api/learning/sections/directory` 响应模型，恢复契约闸门 |
| `frontend/src/types/api-generated.ts` | 由 backend OpenAPI 重新生成 |

## 验证结果（2026-12-11）

| 项目 | 命令/范围 | 结果 |
| --- | --- | --- |
| 后端代理与错误语义 | `pytest tests/test_agentarts_chat.py` | **16 passed** |
| 后端契约与目录模型 | `pytest tests/test_learning_run_api_contract.py tests/test_export_openapi.py` | 合计 **23 passed**（含代理 16） |
| backend 导入冒烟 | `python -c "import app.main"` | `import ok` |
| OpenAPI/TS 漂移 | `tools/export_openapi.py --check` | `contract types up to date` |
| 响应模型闸门 | `tools/audit_response_models.py --check` | `156/252 modeled`，无新增缺失 |
| 前端全量单测 | `npm run test` | **56 文件 / 398 passed** |
| 前端类型检查 | `npx vue-tsc --noEmit` | 通过 |
| 前端生产构建（默认关闭） | `npm run build` | 通过；路由和菜单不注册 |
| 前端生产构建（显式开启） | `VITE_AGENTARTS_DEMO_ENABLED=true npm run build` | 通过；页面 chunk 生成 |
| 本机页面视觉冒烟（模拟 8006） | 浏览器打开 `/student/chat/agentarts`，发送 1 问并展开运行详情 | 通过；页面、回答、工具/来源和抽屉均正常。**模拟响应，不是真实 AgentArts** |

## 计划验收对照

| 计划验收项 | 状态 | 证据/边界 |
| --- | --- | --- |
| 开启开关：页面可打开，4 个固定问题均有回答；每个回答可看到工具/来源 | 部分 | 路由、菜单、四问、工具/来源和运行详情已实现；未连接真实运行时，四问真实回答未验 |
| 关闭开关：菜单和路由不可见，原工作台聊天/练习/任务页面回归通过 | 工程通过 | 前端开关测试 + 全量 398 项 + 类型/构建通过；未做浏览器逐页回归 |
| 直接访问 `/student/chat/agentarts`，关闭状态返回 404/重定向，不出现空白页 | 工程通过 | 关闭时路由不注册，落到既有 404；未做真实浏览器截图 |
| 浏览器 Network 不存在 AgentArts API Key、学生 JWT 以外的云凭据 | 工程通过 | 页面只请求 `/api/agentarts/chat`；后端测试断言响应不含 API Key；未抓真实浏览器 Network |
| backend 代理 401/403/超时/空响应有明确错误，不把错误当成功 | 工程通过 | 16 项代理测试覆盖；上游 401/403 映射为 502，避免前端登出 |
| 原 `Chat.vue` 与 `useChat` 无行为变化；原前端测试、类型检查、生产构建通过 | 工程通过 | 未改原聊天文件；前端全量 398 项、`vue-tsc`、构建通过 |
| 下线演练：关开关 + 停路由/代理后，原程序仍可登录、聊天、练习 | 未执行 | 已验证默认关闭构建；停运行时、Caddy/Redis/演示数据清理需在演示环境按接口文档执行 |

## 未验证与风险

- **未调用真实 AgentArts 运行时**：本机没有 `AGENTARTS_INVOKE_URL`/`AGENTARTS_API_KEY`，四问真实回答、工具链、运行时休眠/冷启动和耗时未验；本机浏览器冒烟使用模拟 8006 响应，只证明页面骨架。
- **真实浏览器四问未验**：未在真实运行时下走 3～4 分钟连续四问，也未抓 Network 核对云凭据；模拟响应下的页面、错误态和运行详情抽屉已做视觉冒烟。
- **单学生限制**：运行时的 MCP/辅导身份由部署侧注入的演示学生令牌决定；本入口只做登录学生校验和会话命名空间，不实现运行时侧多账号隔离。
- **下线未演练**：默认关闭和 404 语义已测，但停运行时、撤 Key、清 Caddy/Redis/`learning_section_asks` 仍需按接口文档在演示环境执行。
- **生产部署未验**：前端构建到 ECS/Caddy、IP 证书续期、ECS 开关机和运行时费用仍按 AgentArts 部署记录管理。

## 复跑命令

```bash
cd 智教慧学-学生端/backend
.venv/Scripts/python.exe -B -m pytest tests/test_agentarts_chat.py -q
.venv/Scripts/python.exe -B tools/export_openapi.py --check
.venv/Scripts/python.exe -B tools/audit_response_models.py --check

cd ../frontend
npm run test
npx vue-tsc --noEmit
npm run build
VITE_AGENTARTS_DEMO_ENABLED=true npm run build
```
