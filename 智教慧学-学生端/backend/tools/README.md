# backend/tools 目录

`runbook/` 放当前可复用的运维、覆盖自检与发布闸门；`audits/` 放只读审计和离线评测；`archive/` 放一次性验收、迁移、回填与旧安装脚本，文件末尾带 ARCHIVED 标记。根目录保留发布四件套、A01～A15 验收、P8 矩阵和 `evaluate_checkpoint_pilot.py` 兼容入口。`fixtures/` 保持原位，供测试和脚本共用。

`runbook/backfill_kg_node_uid.py`：知识点 UID 只读盘点、空 UID 回填和按报告回滚；默认 dry-run，`--apply` 才写，`--rollback-report` 需同时加 `--apply`。

`export_openapi.py`：从 `app.main:app` 生成 OpenAPI 和 `frontend/src/types/api-generated.ts`；`--write` 更新，`--check` 用于 CI 漂移检查，`--json-out` 可选导出 `openapi.json`。无 `properties` 的对象按 `additionalProperties` 生成 `Record<string, T>`。

`audit_response_models.py`：审计 `/api/**` 路由的 `response_model` 覆盖率，基线在 `backend/tests/response_model_baseline.json`；`--write` 更新存量基线，`--check` 拦截新增无模型路由。

`visual_w14_offline_loop.py`：W14 零付费离线最小闭环夹具。执行三示例规格预检、线性双端队列状态派生场景与九场景已知真值故障矩阵（分母分离）、动作权限门、浏览器诊断契约与 Agent 停止反馈探针，并校验白名单日志；模型调用与令牌固定为 0，不接线生产默认路径。

`visual_w14_topics.py`：W14 四代表主题冻结夹具独立验收工具。校验 `fixtures/w14/representative_topics.json` 与清单摘要、四题 TeachingSpec、14 个语义场景、独立属性与 3 个锦标赛变形关系；只读、零模型、零网络。
