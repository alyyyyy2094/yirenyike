"""AI 测试环境的最小占位配置；不提供真实 Key，也不改变生产读取顺序。"""
import os

os.environ.setdefault(
    "SERVICE_TOKEN", "ci-service-token-0123456789abcdef0123456789abcdef"
)
# 描述融合等单测依赖“模型已配置”分支；LLMClient 均由替身替换，不会出网。
os.environ.setdefault("KG_MODEL_BASE_URL", "https://api.example.invalid")
os.environ.setdefault("KG_MODEL_NAME", "ci-kg-model")
