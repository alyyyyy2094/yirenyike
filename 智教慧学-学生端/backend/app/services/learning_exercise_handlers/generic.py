"""通用兜底练法：按步骤中的状态字段生成 state/operation/fault。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_STATE_FIELDS = {
    "bfs": ("queue", "队列顺序"),
    "dfs": ("order", "访问顺序"),
    "circular_queue": ("rear", "rear 下标"),
    "queue": ("queue", "队列内容"),
    "stack": ("top", "栈顶"),
    "quick_partition": ("array", "数组"),
    "binary_search": ("mid", "mid 下标"),
    "tree_inorder": ("order", "访问序列"),
    "heap_sort": ("values", "数组"),
    "merge_sort_full": ("values", "数组"),
    "radix_sort_full": ("values", "数组"),
    "hash_trace": ("slots", "哈希表"),
    "avl_rotate": ("values", "中序序列"),
    "doubly_linked": ("order", "链表顺序"),
    "shell_sort": ("values", "数组"),
    "binary_insert": ("values", "数组"),
    "btree_insert": ("leaf_keys", "叶子层关键字"),
    "bplus_insert": ("leaf_keys", "叶子层关键字"),
    "bracket_match": ("stack", "栈"),
    "expression_eval": ("stack", "操作数栈"),
    "number_base_out": ("remainder", "余数"),
    "number_base_in": ("contribution", "位权贡献"),
    "union_find": ("parents", "父指针数组"),
}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, case, steps, description, form = (
        ctx.arguments, ctx.case, ctx.steps, ctx.description, ctx.form
    )
    if form not in ("state", "operation", "fault"):
        raise ValueError("未知练法。")
    key, label = _STATE_FIELDS.get(case["algorithm"], ("", ""))
    operation_checks = [("operation", "本次操作"), ("current", "处理的节点"), ("vertex", "处理的节点"),
                        ("value", "当前元素"), ("active", "当前节点")]
    state_checks = [(key, label), ("array", "数组"), ("visited", "已访问节点"),
                    ("mid", "mid 下标"), ("count", "当前计数"), ("active_index", "当前下标")]
    operation_cells = [(index, name, tokens(frame[field])) for index, frame in enumerate(steps, 1)
                       for field, name in operation_checks if field in frame and tokens(frame[field])]
    state_cells = [(index, name, tokens(frame[field])) for index, frame in enumerate(steps, 1)
                   for field, name in state_checks if field in frame and tokens(frame[field])]
    cells = (operation_cells or state_cells) if form == "operation" else (state_cells or operation_cells)
    if not cells:
        raise ValueError("这个算例没有可独立核对的状态字段。")
    if form == "operation":
        index, name, expected = cells[0]
    elif form == "fault":
        index, name, expected = cells[-1]
    else:
        index, name, expected = cells[len(cells) // 2]
    prompt = f"执行完第 {index} 步，填写{name}。多个值用空格分隔，空状态填「空」。"
    if form == "fault":
        wrong = "空" if expected != ["空"] else ("1" if expected != ["1"] else "0")
        prompt = f"有人在第 {index} 步记录的{name}为「{wrong}」。纠正该记录。多个值用空格分隔。"
    choices = []
    if form == "operation" and case["algorithm"] == "bfs" and name == "当前节点":
        graph_nodes = sorted({vertex for edge in ctx.base.get("edges", ()) for vertex in edge})
        if len(expected) == 1 and len(graph_nodes) > 1:
            choices = [{"id": f"node-{number}", "label": vertex} for number, vertex in enumerate(graph_nodes, 1)]
            prompt = f"执行第 {index} 步时，应从队首取出哪个节点？"
    return {"prompt": f"{description}\n{prompt}", "expected": expected, "field": name, "form": form,
            "choices": choices}
