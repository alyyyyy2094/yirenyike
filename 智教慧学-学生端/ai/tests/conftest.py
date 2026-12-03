"""AI 测试的隔离服务令牌；不覆盖本地 .env 中的其他配置。"""
import os

os.environ.setdefault(
    "SERVICE_TOKEN",
    "ci-ai-service-token-000000000000000000000000000000",
)
