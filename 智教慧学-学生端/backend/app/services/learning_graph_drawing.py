# -*- coding: utf-8 -*-
"""图算法确定性演算（兼容旧导入路径）。

实现已迁至 :mod:`app.services.learning_algorithms.graph`；本模块只做转导出。
"""
from app.services.learning_algorithms.graph import (
    critical_path_trace,
    dfs_trace,
    prim_trace,
    topological_trace,
)

__all__ = ["dfs_trace", "prim_trace", "topological_trace", "critical_path_trace"]
