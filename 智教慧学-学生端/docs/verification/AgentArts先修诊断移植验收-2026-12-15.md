# AgentArts 先修诊断移植验收

> 类型：验收 | 状态：代码与入口测试通过，云端镜像待发布 | 创建：2026-12-15 | 更新：2026-12-15 | 负责人：CommandCode
> 关联：[先修诊断接口](../interfaces/先修诊断与前置检查-接口-2026-12-14.md) · [先修诊断验收](先修诊断与前置检查验收-2026-12-14.md) · [部署指南](../../部署指南.md) · [AgentArts 网页验收](AgentArts竞赛学生网页验收-2026-12-11.md)

本记录覆盖把已合并的先修诊断（PR #198）移植到 AgentArts 工作台直迁入口的代码、配置与入口级验收。依照“移植不是重做”，复用同一份 backend P4 教学运行时、内嵌学习 Agent 和前端工作台，不新增第二套先修实现。

## 代码复用与入口

- AgentArts 工作台运行时镜像由 `backend/Dockerfile` 的 `agentarts-workspace` target 构建：后端 `app/` 与 `agents/learning_agent/learning_agent` 源码直接来自本仓库，先修服务、`trace_prerequisite_gap`、P4 检查题/分流、轨迹事件和预览曝光自动随镜像带入。
- 竞赛页通过常驻后端 `/api/agentarts/workspace/runtime/{path}` 代理到云端 `/invocations`，再进入同一 FastAPI 后端；`turns`、`waits/{id}/resume`、`turns/{id}/events`、`turns/{id}/trace` 均复用原工作台协议，无需新增代理路径或 MCP 工具。
- 云端运行时需显式设置 `TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS=on`（可先 `shadow`）；该配置已在 `config.py` 与 `.env.example` 中登记，云端不会因为常驻端的配置自动继承。
- 新增 `AGENTARTS_WORKSPACE_SESSION_PREFIX`（默认 `workspace-exec1-u`）控制常驻端调用云端时的沙箱会话前缀；发布新镜像时切换前缀可强制新沙箱，避免旧沙箱继续运行旧镜像。默认值保持与既有测试/接口一致。

## 本地验证

```bash
cd 智教慧学-学生端/backend
pytest tests/test_agentarts_workspace_port.py -q
# 10 passed
```

- 新增 `test_prerequisite_probe_wait_resume_through_agentarts`：经 `/api/agentarts/workspace/runtime` → 常驻代理 → `/invocations` → 云端同一 FastAPI 应用，发起 `capability=diagnose` 的 BFS 请求；断言：
  - 返回 `wait.status=waiting`，`wait.binding.prerequisite_probe=true`，`diagnosis_report.data.probe_issued=true`，`prerequisite_gap.decision.recommended=probe_prerequisite`；
  - 公开快照不含答案键 `"key"`；服务端等待载荷保存题面与答案键；`learning_preview_exposures` 记录 `source_kind=runtime_preview`、`source_id=probe:<turn_id>`、 `variant_signature=question.shape`；
  - SSE 事件流包含 `prerequisite_gap`，`/trace` 与恢复后的 trace 均显示 `accepted_site=agentarts`、回合与步骤归属云端；
  - 通过 AgentArts 代理恢复正确答案，回合完成并产生 `practice_feedback`：`branch=return_to_current`、`correct=true`、`recorded_grade=false`。
- 新增 `test_workspace_session_prefix_is_configurable`：默认仍为 `workspace-exec1-u<student>`，修改配置后可得到新前缀。
- 本地镜像构建：`docker buildx build --platform linux/amd64 --build-context agent-source=../agents/learning_agent/learning_agent --target agentarts-workspace --load -t yirenyike-agentarts-workspace:prerequisite-20261215 .` 成功；容器内可导入 `app.agentarts_entrypoint`、`prerequisite_gap` 与 `RolesMixin`，`workspace_session(7)` 返回 `workspace-exec1-u7`。仅本地构建，未推送 SWR。
- 既有真实模型与浏览器验收（BFS + fifo → `先进先出` → `section:3.3`、答对/答错分流、`compare_trace → where`、Edge 小卡、掌握度不变）见[先修诊断验收](先修诊断与前置检查验收-2026-12-14.md)；本轮未改先修业务逻辑。

## 发布到 AgentArts 的步骤（部署侧）

1. 确认已包含 PR #198 的主线代码；从 `backend/` 构建 `agentarts-workspace` 镜像并推送 SWR，更新 AgentArts 工作台运行时默认端点/镜像摘要（架构按运行时实际架构选择）。
2. 云端运行时环境显式设置 `TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS=on`（先 `shadow` 验证事件与日志，再切 `on`）；保留现有 `AGENTARTS_WORKSPACE_RUNTIME=true`、内嵌学习 Agent、模型/私网代理、JWT 与共享库/Redis 配置。若常驻端 `/student/plan` 也要开启，同样设置常驻端开关。
3. 常驻端在云端镜像更新并核对默认端点后，将 `AGENTARTS_WORKSPACE_SESSION_PREFIX` 切到新值（例如 `workspace-exec2-u`）并重启，强制新会话使用新沙箱；旧等待记录仍按学生账号从数据库读取。发布前保留上一版已验证工作台镜像、旧前缀与配置供回退。
4. 用 `VITE_AGENTARTS_DEMO_ENABLED=true npm run build` 重新构建前端静态资源并发布，使竞赛页工作台包含先修小卡与轨迹事件中文标签。
5. 在 AgentArts 入口复验：BFS + fifo 诊断出 `先进先出` / `section:3.3` 检查题、答对/答错分流、等待/恢复/SSE/刷新回读、`execution_site=agentarts`、公开快照无答案键、掌握度哈希不变；再回归 `/student/plan`。

## 未验边界

- 当前环境未执行 SWR 推送、AgentArts 运行时镜像更新或真实云端浏览器验收（需要部署侧云凭据/控制台权限）；完成发布后需补云端实测记录。
- 未运行旧高代码/MCP 低代码对话入口；该入口已于 2026-12-12 退场，本次只移植当前工作台直迁入口。
- 未在云端复跑全部备选软先修链或 A4 未确认/mastered 反例；这些仍按先修验收记录的边界执行。
