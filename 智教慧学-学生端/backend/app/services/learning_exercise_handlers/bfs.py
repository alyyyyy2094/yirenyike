"""BFS 练法：队列状态、出队节点与延迟标记对照。"""
from __future__ import annotations

from app.services.learning_algorithms.graph import bfs_trace
from app.services.learning_exercise_handlers.common import ExerciseContext, format_tokens, tokens


def _bfs_alternative(arguments, steps: list[dict]):
    _, delayed = bfs_trace(arguments.edges or (), arguments.start or "",
                           neighbor_order=arguments.neighbor_order, late_marking=True)
    return next(((index, current, alternate) for index, (current, alternate)
                 in enumerate(zip(steps, delayed), 1) if current["queue"] != alternate["queue"]), None)


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if form == "state" and arguments.algorithm == "bfs":
        if alternative := _bfs_alternative(arguments, steps):
            index, current, alternate = alternative
            return {
                "prompt": f"{description}\n处理完第 {index - 1} 个出队节点，填写此时的队列（队首在左）。",
                "expected": tokens(current["queue"]), "alternative": tokens(alternate["queue"]),
                "field": "队列顺序", "form": form, "skill_id": "bfs.discovery",
                "candidate_id": "bfs.mark_on_dequeue",
            }
    if form == "operation" and arguments.algorithm == "bfs":
        nodes = sorted({vertex for edge in (arguments.edges or ()) for vertex in edge})
        for index, frame in enumerate(steps, 1):
            if active := frame.get("active"):
                return {
                    "prompt": f"{description}\n执行第 {index} 步时，应从队首取出哪个节点？",
                    "expected": [str(active)], "field": "出队节点", "form": form,
                    "choices": [{"id": f"node-{number}", "label": vertex}
                                for number, vertex in enumerate(nodes, 1)] if len(nodes) > 1 else [],
                }
    if form == "fault" and arguments.algorithm == "bfs":
        if alternative := _bfs_alternative(arguments, steps):
            index, current, alternate = alternative
            expected, wrong = tokens(current["queue"]), tokens(alternate["queue"])
            return {
                "prompt": f"{description}\n有人在第 {index} 步记录的队列为「{format_tokens(wrong)}」。纠正该记录。",
                "expected": expected, "alternative": wrong,
                "field": "队列顺序", "form": form, "skill_id": "bfs.discovery",
                "candidate_id": "bfs.mark_on_dequeue",
            }
    return None
