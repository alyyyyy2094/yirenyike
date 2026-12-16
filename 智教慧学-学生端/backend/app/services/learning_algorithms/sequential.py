"""顺序表确定性演算：连续存放、插入/删除时的元素移动。

操作串格式（位置从 1 起）：
- ``insert:2:25`` 在第 2 位插入 25；
- ``delete:3`` 删除第 3 位；
- ``append:9`` 在表尾追加 9；
- ``get:1`` 按位置访问。

地址是示意偏移（基址 1000、每格 4 字节），不暗示真实进程地址。
"""
from __future__ import annotations


def _frame(array: list[int], text: str, moved: tuple[int, ...] = ()) -> dict:
    return {
        "text": text,
        "array": list(array),
        "moved": list(moved),
        "indices": list(range(len(array))),
        "addresses": [1000 + 4 * index for index in range(len(array))],
    }


def sequential_list_trace(values: list[int], operations: list[str]) -> list[dict]:
    array = list(values)
    frames = [_frame(array, "初始顺序表：元素连续存放，按 0 开始的下标访问。")]
    for raw in operations:
        op = str(raw).strip().replace("：", ":").lower()
        name, _, rest = op.partition(":")
        try:
            if name in {"insert", "插入"}:
                position, _, value = rest.partition(":")
                index = int(position) - 1
                if index < 0 or index > len(array):
                    raise ValueError("插入位置越界")
                array.insert(index, int(value))
                moved = tuple(range(index, len(array)))
                frames.append(_frame(array, f"在第 {index + 1} 位插入 {value}：下标 {index} 及之后后移一格。", moved))
            elif name in {"delete", "删除"}:
                index = int(rest) - 1
                if index < 0 or index >= len(array):
                    raise ValueError("删除位置越界")
                removed = array.pop(index)
                moved = tuple(range(index, len(array)))
                frames.append(_frame(array, f"删除第 {index + 1} 位元素 {removed}：其后元素前移一格。", moved))
            elif name in {"append", "追加"}:
                array.append(int(rest))
                frames.append(_frame(array, f"在表尾追加 {rest}。", (len(array) - 1,)))
            elif name in {"get", "访问"}:
                index = int(rest) - 1
                if index < 0 or index >= len(array):
                    raise ValueError("访问位置越界")
                frames.append(_frame(array, f"访问下标 {index}：地址 {1000 + 4 * index}，值 {array[index]}。", (index,)))
            else:
                raise ValueError("未知操作")
        except ValueError as exc:
            if str(exc) in {"插入位置越界", "删除位置越界", "访问位置越界"}:
                raise
            raise ValueError(
                "顺序表操作格式为 insert:位置:值、delete:位置、append:值 或 get:位置（位置从 1 起）。"
            ) from None
    return frames


__all__ = ["sequential_list_trace"]
