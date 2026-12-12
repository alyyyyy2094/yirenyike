# AgentArts 竞赛学生网页验收

> 类型：验收 | 状态：工作台直迁，v21 仅作历史记录 | 创建：2026-12-11 | 更新：2026-12-13 | 负责人：项目维护者
> 关联：[竞赛网页计划](../plans/一人一课-AgentArts竞赛学生网页与可下线入口-计划-2026-12-11.md)、[工作台能力迁移计划](../plans/一人一课-AgentArts工作台能力迁移-计划-2026-12-11.md)、[正式任务全编排计划](../plans/一人一课-AgentArts正式任务全编排-计划-2026-12-12.md)、[接口](../interfaces/AgentArts竞赛学生网页-接口-2026-12-11.md)
> 边界：本记录证明本机页面、代理、开关、完整工作台页签、真实 AgentArts 四问、本机正式任务全生命周期，以及 ECS v21 运行时/正式任务桥/Caddy 静态前端全链路；未做多账号运行时隔离、生产回滚和下线演练，不代表可长期无人运维。

## 执行归属与链路（2026-12-13）

- 部署记录为 `yirenyike-workbench-port` 默认端点指向 `v5`，数据库 061。最初验证发现旧沙箱固定到原版本，且新沙箱直连模型超时。先恢复可用镜像，再引入新的沙箱会话前缀和固定目的地私网连接。转发测试中非指定目标返回 403，指定主机 TLS 1.3 证书校验成功。
- 合成账号对同一 BFS 标记时机问题分别请求原工作台与竞赛入口。两轮均完成路由和教学协调，执行位置分别为 ecs 和 agentarts。竞赛页目标解析也返回原业务结果。一次较早的云端协调首试失败，重试成功，链路保留两次尝试。
- Chrome 实测竞赛页发送五节点图，收到 SSE，展开执行链路看到模型路由、演示能力、`simulate_example`、结果校验和结束事件。刷新后同一回合记录一致。通过普通页接口读取同一记录仍显示 AgentArts，缺少归属的历史行显示未记录。该算例调用内置工具，未验证外部 MCP 调用。
- 本地验证覆盖普通学生不能发起恢复、跨账号拒绝、重复恢复、历史回合、执行互斥、等待续答和模型传输。线上使用合成账号验证实际回合，未在生产强杀正在授课的进程。浏览器记录属于应用层证据，不作为云平台审计日志。

## v21 退场验证（2026-12-12）

- 清理后只注册 `/api/agentarts/workspace/runtime/{path:path}`。删除聊天、会话、任务桥及其账号豁免，OpenAPI 操作数从 316 降至 253。保留原工作台教学流程、账号鉴权与共享 MCP。
- 后端工作台代理、账号边界、教学运行时定向测试 25 项通过。前端 392 项通过，竞赛构建和类型检查通过。镜像隔离导入确认旧聊天模块不可用。
- 切换前检查 ECS 访问日志和旧会话更新时间，未发现切换验收后的普通旧对话活动。旧云端未开启独立调用日志，无法据此排除绕过会话读写的直接评测调用。下面记录的旧配置和回退方法不再适用。

## 工作台直迁验收（2026-12-12）

- 使用内存数据库和合成账号串起常驻代理、AgentArts 入口和原工作台 FastAPI，验证创建会话、等待、SSE、恢复后读回同一原生快照、跨账号拒绝、过期与普通凭据拒绝、关闭开关与未配置响应。
- 本地回归 196 项、115 子测试和前端 401 项通过。类型检查、开启竞赛开关的构建、OpenAPI、响应模型基线与本地 x86_64 镜像启动通过。
- `yirenyike-workbench-port:v1` 使用私有 SWR 的 `workbench-port-20261212-fa0259e` 镜像，在 ECS 同一 VPC 内访问四类业务依赖。公网探测四个中继端口均不可达。
- 合成测试学生经 ECS 代理访问真实 AgentArts，已验证 P5、原工作台与云端同一回合快照以及 SSE。二路归并沿用 `[3,1,2,5,4]` 从流程图换表格，复合请求按 `tutor → demo` 交付，待答单选切填空且无原题错答回执。正式提交返回已执行，普通回执读取为 `synced`，刷新回读同一个效果。
- 公网站点已切换。首轮切换发现旧 v21 配置来自旧容器内生效设置，重新用完整生效设置部署后，旧 v21 对话调用返回 200。真实 Chrome 核对线上竞赛页发消息收到 AgentArts SSE，刷新后同一轮仍可见。旧运行时、原 ECS 后端和站点 Caddy 配置保留供回退。
- 下文为旧 v21 的验收记录。

## 结论

计划中的 P1～P3 已完成，并追加“完整工作台进入竞赛页”：

- 后端 `/api/agentarts/chat`：学生 JWT、服务端运行时地址/API Key、会话命名空间、字段白名单和错误映射；
- 前端 `/student/chat/agentarts`：两个页签，**教学任务**复用完整 `LearningWorkspace`，**AgentArts 对话**保留四问、工具/来源和运行详情；
- 正式任务可由 highcode 在对话内创建、确认、进入、提示、诊断、补练和提交学生明确给出的答案；判分、掌握度、SM-2 或任务账本仍由原 backend `LearningWriteEntry` 执行；
- 内部桥已扩展为完整生命周期；本机真实执行“创建 6.3 任务 → 确认 → 进入阅读 → 完成阅读 → 进入练习 → 提示 → 提交 → 诊断 → 结束 → 删除”通过；
- ECS 已部署 `teaching-agent:v21`、完整正式任务桥和 Caddy 静态前端；页面 AgentArts 对话已完成“创建 6.3 → 确认 → 进入阅读 → 读完 → 进入练习 → 提示 → 提交 → 诊断 → 结束”，测试任务已删除；
- BFS/DFS 等步级算例返回 `visual_frames`，页面可“上一步/播放/下一步/拖动进度条”逐步演示，不再只显示最后一帧；
- BFS/DFS 演算会返回 `visual.kind=graph`，页面用 `GraphDiagram` 画出节点、边和访问顺序；ECS 页面实测 5 节点/4 边图正常渲染；
- 树/栈/循环队列/链表/快速排序/归并/折半/KMP/最短路径已支持 `tree`/`sequence`/`table`/`graph` 四类结构渲染；ECS 页面实测二叉树 3 节点、栈 1 格 + top 指针、KMP 3 行表格正常显示；without 模型 Key 也走确定性解析；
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
| 后端代理与错误语义 | `pytest tests/test_agentarts_chat.py` | **22 passed** |
| 正式任务桥 | `pytest tests/test_agentarts_workbench.py` | **10 passed** |
| 高代码工具与客户端 | `python -m unittest discover -s tests` | **17 passed** |
| 后端契约与目录模型 | 代理 + 桥 + 学习任务契约 + OpenAPI 导出器 | 合计 **39 passed** |
| backend 导入冒烟 | `python -c "import app.main"` | `import ok` |
| OpenAPI/TS 漂移 | `tools/export_openapi.py --check` | `contract types up to date` |
| 响应模型闸门 | `tools/audit_response_models.py --check` | `216/312 modeled`，无新增缺失 |
| 前端全量单测 | `npm run test` | **56 文件 / 401 passed** |
| 前端类型检查 | `npx vue-tsc --noEmit` | 通过 |
| 前端生产构建（显式开启） | `VITE_AGENTARTS_DEMO_ENABLED=true npm run build` | 通过 |
| backend `/ready` | 本机 Docker + backend + AI | `ready`，迁移 060，AI ok |
| 工作台页签 | 打开任务历史并进入一个已完成任务 | 读取到 2 个已完成任务；进入 8.5 归并排序后 URL 保持 `/student/chat/agentarts?task=...`，完整任务/步骤/8/8 进度正常 |
| 正式任务桥真实本机（旧） | bridge `POST /runs` → `POST commands end` → `DELETE` | 6.3 任务创建为 `awaiting_confirmation`，结束后 `ended`，删除 200；测试任务已清理 |
| 正式任务桥真实本机（全生命周期） | `test_agentarts_bridge_full.py` | 创建 `awaiting_confirmation` → 确认 `active` → 进入阅读 → 完成阅读 → 进入练习 → 提示 → 提交 `correct=true` → 诊断请求 → 结束 `ended` → 删除 200；测试学生 214，任务已清理 |
| highcode 工具真实本机 | `test_agentarts_tools_full.py`（不调用云端模型） | 9 个连续对话步骤全部成功：创建、确认、进入、读完、进入练习、提示、提交、诊断、结束；动作标签随状态变化 |
| ECS 运行时 | AgentArts `yirenyike-highcode` | 镜像 `teaching-agent:v21`，版本 `v21`，状态 READY；`WORKBENCH_URL` 指向 `/session-<随机>/workbench` |
| ECS 后端桥 | `/session-<随机>/workbench/*` | 30 条内部路由已加载；服务令牌 + `X-Student-ID:66` 可读当前任务、确认、进入、答复和删除 |
| ECS 前端 | Caddy 静态页 + `/api/*` 代理 | `/` 与 `/student/chat/agentarts` 返回 SPA，`/health` 200，新正式任务快捷问题已显示 |
| ECS 全链路（v21） | 页面 AgentArts 对话 9 步 | 创建 6.3 任务 → 确认 → 进入阅读 → 读完 → 进入练习 → 提示 → 提交（判分正确）→ 诊断（返回暂未完成提示）→ 结束；测试任务已删除 |
| BFS 图渲染 | ECS 页面“用 BFS 演算 A—B、A—C、B—D、C—E” | 返回 `visual.kind=graph`；页面渲染 5 个节点、4 条边，图下显示“BFS 访问顺序：A → B → C → D → E” |
| 树/序列/表格渲染 | ECS 页面“先序遍历二叉树：根 A，左 B，右 C”“用栈演示 A、B 入栈后出栈”“KMP 匹配主串 ABABABC，模式串 ABABC” | 二叉树 3 节点；栈序列 1 格 + top；KMP 表格 3 行（主串/模式串/next），均正常显示 |
| 专用结构渲染 | ECS 页面 AVL、B/B+ 树、链地址哈希、稀疏矩阵、广义表、多路归并、置换选择、败者树、并查集 | AVL 5 节点树；B/B+ 树多叉节点图；散列表 5 桶；稀疏矩阵 3×3 网格；广义表嵌套树；多路归并/置换/败者树表格；并查集森林图均返回并渲染 |
| 逐步播放 | ECS 页面“用 BFS 演算 A—B、A—C、B—D、C—E” | `visual_frames` 6 帧；第 1 帧 0 个激活节点，第 2 帧 1 个；上一步/播放/下一步/进度条/第 n / 6 步正常 |
| AgentArts 四问 | ECS v21 真实运行时 | 4/4 有回答、工具和来源；证据数值随演示学生作答更新 |

### 真实四问明细

| 问题 | 工具/来源 | 结果 |
| --- | --- | --- |
| 读取我 6.3 的学习证据 | `read_learning_evidence`；来源 6.3 图的遍历 | 掌握度 1.31、作答 10、正确 2、错题 7、待复习 7；约 1.07 秒 |
| 用 BFS 演算 A—B、A—C、B—D、C—E | `simulate_example` | 返回 A→B→C→D→E 的完整队列步骤；约 61 ms |
| 先看 6.3 证据，再讲讲 BFS | `read_learning_evidence`；来源 6.3 图的遍历 | 证据摘要 + BFS 讲解 + 检查题；约 3.63 秒 |
| 6.3 教材原文里 BFS 用什么数据结构 | `find_reference` + `search_textbook` | 返回教材片段和多条来源；约 76 ms |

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
| AgentArts 对话执行正式任务 | ECS v21 通过 | 页面 9 步：确认、进入阅读、完成阅读、进入练习、提示、提交、诊断、结束；动作标签随状态变化；测试任务已删除 |
| 下线演练：关开关 + 停路由/代理后，原程序仍可登录、聊天、练习 | 未执行 | 已验证默认关闭构建；停运行时、Caddy/Redis/演示数据清理需在演示环境按接口文档执行 |

## 未验证与风险

- **ECS 前端仍是演示部署**：静态目录通过 `docker cp` 放入 Caddy，容器重建后会丢失；未改成镜像或 compose volume。
- **提交会真实写入学习账本**：ECS 演示用测试任务提交后已结束/删除，但掌握度和 SM-2 的增量不会随任务删除回滚；正式验收应使用专用测试学生。
- **诊断模型依赖 AI 服务**：ECS 诊断返回“暂未完成”，判分和回执正常；需单独排查 AI 诊断模型配置，不能把诊断失败当作成功。
- **单学生限制**：正式任务桥只允许 `AGENTARTS_DEMO_STUDENT_ID` 指定的演示学生；运行时的 MCP/辅导身份仍由部署侧令牌决定，不实现运行时侧多账号隔离。
- **生产回滚/长期稳定性未验**：未做 Caddy 回滚、运行时 v10 回退、ECS 重启、IP 证书续期、计费关机和长时间运行试验。
- **真实浏览器 Network 未抓取**：页面 9 步已通过真实浏览器和真实运行时完成，但未逐项记录 Network 头。
- **测试任务清理**：本轮创建的 ECS 测试任务（含更早的 `3ac3bc57`、`e37688ba` 待确认任务）均已结束并删除；当前演示学生没有进行中的任务。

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
