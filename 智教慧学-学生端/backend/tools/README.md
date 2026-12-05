# backend/tools 目录

`runbook/` 放当前可复用的运维、覆盖自检与发布闸门；`audits/` 放只读审计和离线评测；`archive/` 放一次性验收、迁移、回填与旧安装脚本，文件末尾带 ARCHIVED 标记。根目录保留发布四件套、A01～A15 验收、P8 矩阵和 `evaluate_checkpoint_pilot.py` 兼容入口。`fixtures/` 保持原位，供测试和脚本共用。

`runbook/backfill_kg_node_uid.py`：知识点 UID 只读盘点、空 UID 回填和按报告回滚；默认 dry-run，`--apply` 才写，`--rollback-report` 需同时加 `--apply`。
