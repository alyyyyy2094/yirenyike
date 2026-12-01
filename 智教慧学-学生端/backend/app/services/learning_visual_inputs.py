# -*- coding: utf-8 -*-
"""可视化输入口径：47 小节与 26 方法各自的可编辑输入类型。

只做静态映射，不连接数据库、不调用模型。审计脚本、覆盖矩阵和前端契约
共用这一份口径，避免“脚本里一套、运行时另一套”。
"""
from __future__ import annotations

GRAPH_SECTIONS = frozenset({"6.1", "6.2", "6.3", "6.4", "6.5", "6.6"})
TREE_SECTIONS = frozenset({"5.1", "5.2", "5.3", "5.4", "5.5", "5.6", "7.3"})
LINEAR_SECTIONS = frozenset({
    "2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7", "2.8",
    "3.1", "3.2", "3.3", "3.4", "3.5",
})
ARRAY_SECTIONS = frozenset({"7.2", "8.2", "8.3", "8.4", "8.5", "8.6", "8.7"})
WEIGHT_SECTIONS = frozenset({"5.6"})
STRING_SECTIONS = frozenset({"4.1", "4.3"})
TABLE_SECTIONS = frozenset({"1.5", "4.2", "5.7", "7.1", "7.4", "7.5", "8.8"})

SECTION_INPUT_KINDS: dict[str, str] = {
    **{code: "graph_canvas" for code in GRAPH_SECTIONS},
    **{code: "tree_canvas" for code in TREE_SECTIONS},
    **{code: "linear_editor" for code in LINEAR_SECTIONS},
    **{code: "array_editor" for code in ARRAY_SECTIONS},
    **{code: "weights_form" for code in WEIGHT_SECTIONS},
    **{code: "string_editor" for code in STRING_SECTIONS},
    **{code: "table_editor" for code in TABLE_SECTIONS},
}

METHOD_INPUT_KINDS: dict[str, str] = {
    "binary_tree": "tree_canvas",
    "rotation": "tree_canvas",
    "table": "table_editor",
    "timeline": "array_editor",
    "graph": "graph_canvas",
}
DEFAULT_METHOD_INPUT = "table_editor"


def section_input_kind(section_code: str | None) -> str:
    """返回小节输入类型；空字符串表示纯阅读/只读。"""
    return SECTION_INPUT_KINDS.get(str(section_code or ""), "")


def section_is_read_only(section_code: str | None) -> bool:
    return not section_input_kind(section_code)


def method_input_kind(diagram: str | None) -> str:
    return METHOD_INPUT_KINDS.get(str(diagram or ""), DEFAULT_METHOD_INPUT)


def section_read_only_reason(section_code: str | None) -> str:
    if section_input_kind(section_code):
        return ""
    return "概念/目录/复杂度章节，只读讲解，无图示输入需求。"
