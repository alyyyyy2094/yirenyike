# 默认入口迁移 Phase 2C-B：submit 与隔离目标环境演练验收

> 类型：验收 | 状态：运行时面板 submit 与七类正式写动作 UI 通过；隔离库排空/回退通过；业务默认关闭 | 创建：2026-11-22 | 更新：2026-11-22 | 负责人：实施 AI Agent
> 关联：[迁移计划](../plans/一人一课-默认入口迁移与旧工作台退出计划-2026-11-22.md) / [Phase 2C-B 验收](默认入口迁移Phase2C-B验收-2026-11-22.md) / [P5 接口](../interfaces/教学AgentP5正式命令适配-2026-11-20.md) / [P8 灰度与回退接口](../interfaces/P8灰度排空与回退接口-2026-11-22.md)
> 边界：本页证明运行时预览面板能在显式开关下执行 `submit`，并在隔离库完成排空、回退与账本核对；**不证明业务库已开启正式写命令，也不证明目标生产部署、多实例或真实模型教学质量**。

## 1. 本轮改动

| 项 | 作用 |
| --- | --- |
| `RuntimeFormalAction` 增加 `submit` | 正式命令面板可显式提交当前活动答案 |
| 题型答案表单 | 选择题显示 A～D 单选项；填空/循环队列按 `answerFields` 逐项输入；树遍历按访问顺序逗号分隔；其他题型保留自由输入 |
| `runtimeSubmitAnswer` | 按旧 `PracticePane` 口径拼答案：填空与树序用英文逗号分隔，选择题使用选项键，判分仍由原服务完成 |
| `lastAttemptId` | 错后补练跟在已提交练习结果后，即使当前活动已切到下一道验证题，仍能指向刚提交的 attempt |
| 提交后刷新 | `applied` 后触发父组件重新读取当前任务；等待/失败/未知不冒充完成 |

## 2. 环境

| 项 | 值 |
| --- | --- |
| 分支 | `feature/p2cb-submit-target-20261122`，基于 main `abc33e07` |
| 隔离库 | `chuma_p4_verify`，Alembic `051` |
| 隔离后端 | `:8007`，`TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED=true`、`INLINE_RUN=true`、canary `100` |
| 隔离前端 | `:8018`，临时 Vite 配置代理 `/api` 到 `:8007` |
| 业务后端/库 | `:8006` + `chuma` 未改动；正式命令开关保持默认关闭 |
| 真实模型 | **0 次** |
| 临时账号 | 900、901、902；复用学生 66 的 6.3 BFS 任务结构克隆，未改学生 66 原任务 |

## 3. 正式写动作 UI 验收

| 动作 | 场景 | 结果 |
| --- | --- | --- |
| `submit`（正确） | 900 练习 BFS，选 C | 回合 `finished`，`formal_effect=applied`；结果卡“本次作答正确”；任务推进到独立验证 |
| `submit`（错误） | 902 练习 BFS，选 A | `applied`；结果卡“本次作答还需练习”；未自动重放 |
| `help` | 900 进入验证活动后求助 | `applied`；任务仍 active，attempt 进入 assisted 语义 |
| `replace` | 同一验证 attempt 换题 | `applied`；活动记录从 2 变 3，验证题被替换为待完成新题 |
| `retry_practice` | 902 错答后点“错后补练” | `applied`；使用刚提交的 attempt，而不是当前下一道验证 activity |
| `pause` | 900 暂停 | `applied`；任务头部变“已暂停”，`runtime-task` 显示 `paused` |
| `resume` | 900 继续 | `applied`；任务恢复“进行中”与 `active` |
| `end` | 902 结束 | `applied`；头部“已主动结束”，任务 `ended` |

每个动作都经过前端“确认执行”二次确认；确认前按钮不发送请求。正式命令开关关闭时，面板只显示“正式命令未启用”，不渲染动作按钮。

效果账本核对（临时账号 900/901/902）：

| 项 | 结果 |
| --- | --- |
| 效果总数 | 9 |
| `applied` | 9 |
| `failed` / `unknown` | 0 / 0 |
| 动作覆盖 | submit 3、help 1、replace 1、retry_practice 1、pause 1、resume 1、end 1 |
| 业务命令 | 13 条 = 9 条正式命令 + 4 条 `enter`；无重复正式命令 |
| 截图 | `_dbbackup/p2cb-submit-20261122/ended-902.png`（本机验收产物，不入库） |

## 4. 隔离目标环境演练

### 4.1 排空

`:8007` 重启为 `TEACHING_RUNTIME_DRAIN_ENABLED=true`：

| 请求 | 结果 |
| --- | --- |
| `GET /workspace/runtime/rollout` | `drain_enabled=true`，`target_version=p5`，`assigned_version=p5` |
| `POST /workspace/runtime/turns` | **503**，错误码 `RUNTIME_DRAINING` |
| `GET /workspace/runtime/turns/{turn_id}` | **200**，历史回合 `finished` 仍可读 |

### 4.2 回退

`:8007` 重启为 `TEACHING_RUNTIME_CANARY_PERCENT=0`、正式命令关闭、教学开关关闭：

| 项 | 结果 |
| --- | --- |
| `rollout.target_version` / `assigned_version` | `p3` / `p3` |
| `rollout.formal_command_version` | `null` |
| `POST` 正式 `end` | **403** `WRITE_NOT_ENABLED` |
| 历史 `end` 任务读取 | **200**，`ended` |
| 历史 `submit` 效果读取 | **200**，`applied` |
| 历史回合读取 | **200**，`finished` |
| 运行时面板正式区 | 显示“正式命令未启用”，动作按钮 0 |
| `tools/teaching_runtime_rollout.py verify` | `rollback_safe_to_read=true`，`unknown_effects=0` |

### 4.3 证据文件

本次演练结果保存在 `_dbbackup/p2cb-submit-20261122/`（不入库）：

- `effects-900-902.json`
- `ledger-reconcile.json`
- `drain-8007.json`
- `rollback-8007.json`
- `rollback-read-8007.json`
- `rollout-status-before.txt`、`rollout-verify-before.txt`
- `rollout-status-rollback.txt`、`rollout-verify-rollback.txt`

## 5. 自动化验证

| 项 | 结果 |
| --- | --- |
| 后端 P5 专项 `tests.test_teaching_runtime_p5` | 8 项通过（新增 submit 参数与分派测试） |
| 后端全量 `unittest discover -s tests` | **1238 项通过 / 1 项跳过** |
| 前端全量 `npm test` | **292 项通过 / 41 文件** |
| `vue-tsc --noEmit` | 通过 |
| 前端生产构建 | 通过 |
| 文档自检 | 369 篇通过（链接、索引、元信息、验收边界与过期措辞） |

## 6. 清理与边界

- 临时学生 900/901/902 及其任务、活动、attempt、效果、回合、事件、命令、曝光、掌握度、复习项、题目和 exercise record 已按精确 ID 删除；学生 66 的任务未被修改。
- `:8007` 与临时前端 `:8018` 已停止；临时 Vite 配置已删除；业务 `:8006`、AI `:8001`、Agent `:8081`、前端 `:8008` 未重启。
- 本轮未新增迁移，业务库仍为 `051`，正式命令与运行时开关均保持业务默认关闭。
- 未覆盖：目标生产部署、多实例滚动发布、真实手机/弱网、跨设备恢复、真实模型教学质量、真人试学；Phase 3 灰度与 Phase 4 切默认/删旧仍未开始。
- `submit` 已由预览面板接管，但默认 `/student/plan` 仍走旧工作台和旧作答组件；不能在对外说明中写成“默认入口已迁移”或“正式写动作已全面接管”。

## 7. 结论

Phase 2C-B 的剩余项中，**submit 已接入运行时预览面板，七类正式写动作完成隔离库 UI 走查；排空、回退和历史账本只读核对通过**。业务默认仍关闭，目标环境验证仍以本机隔离库为准；后续 Phase 3 目标环境预检见[预检与多实例演练](Phase3目标环境预检与多实例演练验收-2026-11-22.md)。
