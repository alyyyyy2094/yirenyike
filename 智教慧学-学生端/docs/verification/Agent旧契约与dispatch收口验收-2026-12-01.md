# Agent 旧契约与 dispatch 收口验收（2026-12-01）

> 类型：验收 | 状态：工程验收通过；删除动作已于 2026-12-02 执行 | 创建：2026-12-01 | 更新：2026-12-02 | 负责人：实施 AI Agent
> 关联：[退场评估](../engineering/Agent旧契约退场评估-2026-12-01.md) · [删除记录](../engineering/Agent旧契约删除-2026-12-02.md) · [Agent 架构硬化接口](../interfaces/Agent架构硬化-2026-11-30.md) · [STATUS](../STATUS.md)
> 边界：本页只验证 2026-12-01 的 dispatch 接线、事件集合和兼容回归；删除结果见[旧契约删除验收](Agent旧契约删除验收-2026-12-02.md)。

## 1. 本轮改动

- `dispatch.py` 拆出 `WIRED_EVENTS`/`RESERVED_EVENTS`，`ROUTES` 与两者并集一致。
- `LlmDiagnosisAgent` 入口调用 `route_event("diagnosis_requested", context.trusted())`。
- `LlmTutoringAgent` 入口在原有活动一致性检查后调用 `route_event("help_requested", ..., activity_id=request.activity_id)`；`TutoringContext.trusted()` 补上 `activity_id`。
- `test_generic_planning.py` 新增事件集合测试。

## 2. 验证结果

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 通用规划/事件集合 | `python -m unittest tests.test_generic_planning -v` | 12 项通过 |
| 诊断 | `python -m unittest tests.test_llm_diagnosis -v` | 24 项通过 |
| 辅导 | `python -m unittest tests.test_llm_tutoring -v` | 28 项通过 |
| Agent 全量 | `python -m unittest discover -s tests -q` | 308 项通过 |
| Schema 快照 | 全量测试内 `test_schema_snapshot` | 67 份不变 |

## 3. 边界

- `/plan` 仍保留并标记 deprecated；v0.1 `PlanningClient` 和历史任务仍可能使用。
- `roles/diagnosis.py`、`roles/tutoring.py`、`adapters/` 在 2026-12-01 仍保留，供离线样例/CLI/测试使用；2026-12-02 已删除。
- `verification_failed`/`effects_failed` 仍为保留事件，没有直接 Agent 模型入口。
- 本轮不改变教学语义、判分、掌握度或正式写权限。

## 4. 未完成

- `/plan` 流量与 v0.1 任务存量统计、CLI/样例迁移、`adapters/` 外部依赖盘点（删除后仍需在发布前核对生产存量）。
- 实际删除旧端点/模块需产品/接口负责人确认，并单独提交、单独回归。
