"""最短路径练法：确定顶点、距离表和 Floyd 矩阵单元。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, distance


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, case, steps, description, form = (
        ctx.arguments, ctx.case, ctx.steps, ctx.description, ctx.form
    )
    if arguments.algorithm != "shortest_path" or not steps:
        return None
    settled = [(index, frame) for index, frame in enumerate(steps, 1) if frame.get("selected")]
    floyd = case.get("method") == "floyd" or arguments.path_method == "floyd"
    if floyd and arguments.floyd_view == "matrix":
        matrix_steps = [(index, frame) for index, frame in enumerate(steps, 1) if frame.get("matrix")]
        if matrix_steps:
            position = max(0, (len(matrix_steps) - 1) // 2)
            index, frame = matrix_steps[position]
            previous = matrix_steps[position - 1][1]["matrix"] if position else None
            cell = None
            for source, row in frame["matrix"].items():
                for target, value in row.items():
                    if source == target:
                        continue
                    if previous is None or previous.get(source, {}).get(target) != value:
                        cell = (source, target, value)
                        break
                if cell:
                    break
            if cell is None:
                source, row = next(iter(frame["matrix"].items()))
                target, value = next((key, val) for key, val in row.items() if key != source)
                cell = (source, target, value)
            source, target, value = cell
            expected = [str(value) if value is not None else "∞"]
            if form == "state":
                return {
                    "prompt": (f"{description}\n第 {index} 轮后，从 {source} 到 {target} "
                               "的最短距离是多少？不可达填 ∞。"),
                    "expected": expected, "field": "矩阵单元", "form": form,
                }
            if form == "fault":
                wrong = [str(int(value) + 1)] if value is not None else ["0"]
                return {
                    "prompt": (f"{description}\n有人记录第 {index} 轮后从 {source} 到 {target} "
                               f"的距离为 {wrong[0]}。请纠正，不可达填 ∞。"),
                    "expected": expected, "alternative": wrong, "field": "矩阵单元", "form": form,
                }
    if form == "operation" and settled:
        index, frame = settled[0]
        nodes = [str(vertex) for vertex in frame["distances"]]
        prompt = (f"{description}\n第 {index} 轮允许经过哪个顶点？"
                  if floyd else f"{description}\n第 {index} 步确定了哪个顶点的最短距离？")
        return {
            "prompt": prompt,
            "expected": [str(frame["selected"])], "field": "确定顶点" if not floyd else "中间顶点",
            "form": form,
            "choices": [{"id": f"node-{number}", "label": vertex}
                        for number, vertex in enumerate(nodes, 1)],
        }
    if form in ("state", "fault") and settled:
        index, frame = settled[-1]
        distances = frame["distances"]
        unit = "轮" if floyd else "步"
        expected = [f"{vertex}={distance(distances[vertex])}" for vertex in distances]
        if form == "state":
            prompt = (f"{description}\n第 {index} {unit}后，按顶点顺序填写距离表，"
                      "格式如 A=0,B=2；无法到达写 ∞。")
            return {"prompt": prompt, "expected": expected, "field": "距离表", "form": form}
        wrong = list(expected)
        for position, value in enumerate(wrong):
            if not value.endswith("=∞"):
                head, _, _ = value.partition("=")
                wrong[position] = f"{head}={int(value.partition('=')[2]) + 1}"
                break
        else:
            wrong[0] = wrong[0].replace("=∞", "=0")
        prompt = (f"{description}\n有人在第 {index} {unit}记录的距离表为 {'、'.join(wrong)}。"
                  "按顶点顺序纠正，格式如 A=0,B=2；无法到达写 ∞。")
        return {"prompt": prompt, "expected": expected, "alternative": wrong,
                "field": "距离表", "form": form}
    return None
