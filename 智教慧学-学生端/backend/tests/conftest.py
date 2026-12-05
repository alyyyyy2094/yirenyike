"""CI/空环境下加载 Settings 所需的非敏感占位配置。

本地 `.env` 仍优先；这里只补没有配置时会导致导入失败的必填字段，
不提供真实 Key，也不改变生产配置读取顺序。
"""
import os

import pytest

_DEFAULTS = {
    "DEBUG": "false",
    "ALLOW_LEGACY_WRITE_WITHOUT_RECEIPT": "true",
    "AI_SERVICE_URL": "http://127.0.0.1:8001",
    "AI_SERVICE_TOKEN": "ci-service-token-0123456789abcdef0123456789abcdef",
    "JWT_SECRET_KEY": "ci-jwt-secret-0123456789abcdef0123456789abcdef",
    "AGE_HOST": "127.0.0.1",
    "AGE_PORT": "5432",
    "AGE_DB": "chuma",
    "AGE_USER": "chuma",
    "AGE_PASSWORD": "chuma",
    "AGE_GRAPH_NAME": "chuma",
    "SERVICE_TOKEN": "ci-service-token-0123456789abcdef0123456789abcdef",
    # 测试用内存 SQLite/替身图，关闭 Redis 图快照避免跨用例复用同一 graph_id 的数据。
    "GRAPH_SNAPSHOT_CACHE_ENABLED": "false",
}

for key, value in _DEFAULTS.items():
    os.environ.setdefault(key, value)


@pytest.fixture(autouse=True)
def _reset_login_rate_limit_between_tests():
    """限流窗口是进程内全局状态；每个测试从空窗口开始，避免顺序耦合。"""
    from app.core.login_rate_limit import reset_login_rate_limit

    reset_login_rate_limit()
    yield
    reset_login_rate_limit()
