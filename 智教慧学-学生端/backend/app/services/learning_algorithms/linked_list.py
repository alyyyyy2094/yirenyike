"""双链表局部指针更新：插入与删除的 prev/next 变化。"""
from __future__ import annotations


def doubly_insert(nodes: list[str], offset: int) -> dict:
    """在 ``offset`` 位置插入 X，返回指针更新、错误项和新结点顺序。"""
    left, right = nodes[offset - 1:offset + 1]
    updates = f"{left}.next=X，X.prev={left}，X.next={right}，{right}.prev=X"
    wrong = f"{left}.next=X，X.prev={right}，X.next={left}，{right}.prev=X"
    order = list(nodes)
    order.insert(offset, "X")
    return {"left": left, "right": right, "updates": updates, "wrong": wrong, "order": order}


def doubly_delete(order: list[str], offset: int) -> dict:
    """删除 ``offset`` 位置结点，返回指针更新、错误项和新结点顺序。"""
    left, removed, right = order[offset - 1:offset + 2]
    updates = f"{left}.next={right}，{right}.prev={left}"
    wrong = f"{left}.next={right}，{right}.prev={removed}"
    new_order = list(order)
    del new_order[offset]
    return {"left": left, "removed": removed, "right": right,
            "updates": updates, "wrong": wrong, "order": new_order}


def doubly_links(nodes: list[str], insert_offset: int, delete_offset: int) -> dict:
    """组合题入口：先插入再删除，返回两步指针更新与操作前的展示顺序。"""
    insert = doubly_insert(nodes, insert_offset)
    delete = doubly_delete(insert["order"], delete_offset)
    return {"insert": insert, "delete": delete, "order": list(insert["order"])}
