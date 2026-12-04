"""工作台算例编排处理器。

`learning_tool_service.simulate_example` 只做入参校验和分发；各算法族的
步骤拼装放在本包，避免单文件继续膨胀。处理器返回 ``None`` 表示不属于
自己的算法，由下一个处理器继续。
"""
from app.services.learning_tool_handlers import (
    advanced,
    fallback,
    graphs,
    hashing,
    linear,
    sorting,
    strings,
    trees,
)

HANDLERS = (
    linear.handle,
    trees.handle,
    sorting.handle,
    hashing.handle,
    strings.handle,
    advanced.handle,
    graphs.handle,
    fallback.handle,
)
