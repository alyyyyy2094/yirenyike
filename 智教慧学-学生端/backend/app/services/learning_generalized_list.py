"""广义表的确定性长度/深度演算（兼容旧导入路径）。

实现已迁至 :mod:`app.services.learning_algorithms.sparse`。
"""
from app.services.learning_algorithms.sparse import (
    GeneralizedItem,
    GeneralizedList,
    GeneralizedListError,
    generalized_list_trace,
    parse_generalized_list,
)

__all__ = [
    "GeneralizedListError",
    "GeneralizedItem",
    "GeneralizedList",
    "parse_generalized_list",
    "generalized_list_trace",
]
