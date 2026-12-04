"""学习方法的统一注册表与后续算法内核包。"""
from app.services.learning_methods.registry import (  # noqa: F401
    METHOD_BY_ID,
    METHOD_CAPABILITIES,
    METHOD_NAMES,
    METHODS,
    READABLE_METHODS,
    READING_ONLY_METHODS,
    MethodSpec,
)
