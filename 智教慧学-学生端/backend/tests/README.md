# backend/tests 约定

本目录有两类“集成”入口，验收口径不同，不要混用：

## 1. 自动收集的集成用例

- `test_integration_real_services.py`：真实 PostgreSQL/AGE/pgvector + Redis 骨架；覆盖迁移单 head、关键 schema、账号范围、跨账号 HTTP 路由、事务回滚/回执恢复、迁移 060 降级再升级、Redis 与 `/ready`。
- `test_integration_teaching_runtime_pg.py`：P3 教学运行时真实 PostgreSQL 随机 schema 用例。
- `test_integration_teaching_runtime_p4_pg.py`：P4 教学运行时真实 PostgreSQL 随机 schema 用例。

三者默认 skip；设置 `INTEGRATION_DATABASE_URL` + `INTEGRATION_REDIS_URL`（或 `TEST_TEACHING_RUNTIME_POSTGRES_URL`）后运行。连接保护见 `integration_guard.py`：库名必须含 `_ci`/`_integration`/`_test`，默认只允许本机。

CI 的 `integration` job 在同一套真实 PostgreSQL/AGE/Redis 上还会安装 AI 轻量依赖，并运行 `ai/tests/test_kg_append_age_integration.py`（AM-01 真实 AGE 追加合并）与 `ai/tests/test_migration_cache_redis_integration.py`（AM-02 真实 Redis 迁移缓存）。

## 2. 手工验收 CLI（不被 pytest 收集）

以下脚本是历史独立库/独立服务的验收工具，需要显式 `--confirm-isolated-database` 或外部服务，不适合放进 CI。CI 只做 `py_compile` 语法检查，不把它们计入自动测试数量：

- `integration_age_learning.py` / `integration_age_bridge.py`
- `integration_full_migration.py` / `integration_stuck_migration.py`
- `integration_learning_http.py` / `integration_practice_flow_http.py`
- `integration_exam_overview_http.py` / `integration_stuck_points_http.py`
- `integration_stage_learning.py`

新增自动集成用例请用 `test_integration_*.py` 命名，并在 `integration_guard.py` 做连接保护；不要再用 `integration_*.py` 伪装成自动测试。
