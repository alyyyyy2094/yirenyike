"""CI/空环境下加载 Settings 所需的非敏感占位配置。

本地 `.env` 仍优先；这里只补没有配置时会导致导入失败的必填字段，
不提供真实 Key，也不改变生产配置读取顺序。
"""
import os

_DEFAULTS = {
    "AI_SERVICE_URL": "http://127.0.0.1:8001",
    "AI_SERVICE_TOKEN": "ci-service-token-000000000000000000000000",
    "JWT_SECRET_KEY": "ci-jwt-secret-000000000000000000000000000000000000000000000000",
    "AGE_HOST": "127.0.0.1",
    "AGE_PORT": "5432",
    "AGE_DB": "chuma",
    "AGE_USER": "chuma",
    "AGE_PASSWORD": "chuma",
    "AGE_GRAPH_NAME": "chuma",
    "SERVICE_TOKEN": "ci-service-token-000000000000000000000000",
}

for key, value in _DEFAULTS.items():
    os.environ.setdefault(key, value)
