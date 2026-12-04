"""可判分练法处理器。

`learning_interactive_examples.exercise` 只负责构造上下文和分发；各算法族
的题面、答案与干扰项放在本包。处理器返回 ``None`` 表示不处理该组合。
"""
from app.services.learning_exercise_handlers import (
    advanced,
    avl,
    basic,
    bfs,
    btree,
    doubly,
    final,
    generalized,
    generic,
    hash,
    insert_sort,
    iterative,
    order,
    queue,
    shortest,
    sorting,
    traversal,
    union,
)

HANDLERS = (
    bfs.handle,
    queue.handle,
    order.handle,
    shortest.handle,
    final.handle,
    union.handle,
    generalized.handle,
    advanced.handle,
    basic.handle,
    iterative.handle,
    traversal.handle,
    btree.handle,
    insert_sort.handle,
    doubly.handle,
    avl.handle,
    hash.handle,
    sorting.handle,
    generic.handle,
)
