"""45 方法错误做法匹配与演算引擎（EP-4，纯函数为主）。

- match_candidates：最多返回 3 条可由程序复算对照的候选，一条对不上返回空；
  只做解释候选，不写能力档。
- simulate_rule：调用现有 learning_algorithms 内核，不复制算法实现。
不调用模型；AI 只在后续负责把已算出的差异讲明白，不能改结果。
"""
from __future__ import annotations

import random
from typing import Any

from app.services.learning_algorithms import graph, sort, tree
from app.services.learning_error_rules import (
    METHOD_NAMES, rule_by_id, rules_for_method,
)


def _edges(values: Any) -> list[tuple]:
    return [tuple(item) for item in (values or [])]


def _adapter_bfs_late_marking(params: dict[str, Any]) -> tuple[dict, dict]:
    edges = _edges(params.get("edges"))
    start = params.get("start", "A")
    correct_events: list[dict] = []
    wrong_events: list[dict] = []
    correct_order, _ = graph.bfs_trace(edges, start, late_marking=False, events=correct_events)
    wrong_order, _ = graph.bfs_trace(edges, start, late_marking=True, events=wrong_events)
    return (
        {"order": correct_order, "events": correct_events},
        {"order": wrong_order, "events": wrong_events},
    )


def _adapter_dfs_directed_only(params: dict[str, Any]) -> tuple[dict, dict]:
    edges = _edges(params.get("edges"))
    start = params.get("start", "A")
    correct = graph.dfs_trace(edges, start, directed=False)
    wrong = graph.dfs_trace(edges, start, directed=True)
    return (
        {"order": correct.get("order"), "steps": correct.get("steps")},
        {"order": wrong.get("order"), "steps": wrong.get("steps")},
    )


def _adapter_shell_gap_one(params: dict[str, Any]) -> tuple[dict, dict]:
    values = list(params.get("values") or [])
    correct_gap = max(1, len(values) // 2)
    correct = sort.shell_pass(values, correct_gap)
    wrong = sort.shell_pass(values, 1)
    return (
        {"gap": correct_gap, "array": correct},
        {"gap": 1, "array": wrong},
    )


def _adapter_preorder_wrong_mode(params: dict[str, Any]) -> tuple[dict, dict]:
    values = list(params.get("values") or [1, 2, 3])
    seed = int(params.get("seed") or 0)
    root = tree.build_bin(values, random.Random(seed))
    correct_order, correct_stacks = tree.iterative_traversal_trace(root, "preorder")
    wrong_order, wrong_stacks = tree.iterative_traversal_trace(root, "inorder")
    return (
        {"mode": "preorder", "order": correct_order, "stacks": correct_stacks},
        {"mode": "inorder", "order": wrong_order, "stacks": wrong_stacks},
    )


def _adapter_dijkstra_undirected(params: dict[str, Any]) -> tuple[dict, dict]:
    edges = _edges(params.get("edges"))
    start = params.get("start", "A")
    target = params.get("target")
    correct = graph.shortest_path_trace(edges, start, target=target, method="dijkstra", directed=True)
    wrong = graph.shortest_path_trace(edges, start, target=target, method="dijkstra", directed=False)
    keys = ("distance", "distances", "routes", "target")
    return (
        {key: correct.get(key) for key in keys},
        {key: wrong.get(key) for key in keys},
    )


ADAPTERS = {
    "bfs.late_marking": _adapter_bfs_late_marking,
    "dfs.directed_only": _adapter_dfs_directed_only,
    "shell.gap_one": _adapter_shell_gap_one,
    "preorder_iterative.wrong_mode": _adapter_preorder_wrong_mode,
    "dijkstra.undirected": _adapter_dijkstra_undirected,
}


def _first_difference(correct: Any, wrong: Any, path: str = "") -> dict[str, Any] | None:
    if type(correct) is not type(wrong):
        return {"path": path or "$", "correct": correct, "wrong": wrong}
    if isinstance(correct, dict):
        for key in sorted(set(correct) | set(wrong)):
            child = f"{path}.{key}" if path else str(key)
            if key not in correct or key not in wrong:
                return {"path": child, "correct": correct.get(key), "wrong": wrong.get(key)}
            diff = _first_difference(correct[key], wrong[key], child)
            if diff is not None:
                return diff
        return None
    if isinstance(correct, list):
        for index in range(max(len(correct), len(wrong))):
            child = f"{path}[{index}]"
            if index >= len(correct) or index >= len(wrong):
                return {
                    "path": child,
                    "correct": correct[index] if index < len(correct) else None,
                    "wrong": wrong[index] if index < len(wrong) else None,
                }
            diff = _first_difference(correct[index], wrong[index], child)
            if diff is not None:
                return diff
        return None
    if correct != wrong:
        return {"path": path or "$", "correct": correct, "wrong": wrong}
    return None


def simulate_rule(rule: str | dict[str, Any], input_data: dict[str, Any] | None = None) -> dict[str, Any]:
    """按规则声明的适配器调用算法内核，返回正确/错误两份结果与差异。"""
    item = rule_by_id(rule) if isinstance(rule, str) else rule
    if not isinstance(item, dict):
        return {"status": "unsupported", "reason": "rule_not_found"}
    rule_id = str(item.get("id") or "")
    simulation = item.get("simulation")
    if item.get("kind") != "simulate" or not isinstance(simulation, dict):
        return {"status": "unsupported", "rule_id": rule_id, "reason": "not_simulate"}
    adapter_name = str(simulation.get("adapter") or "")
    adapter = ADAPTERS.get(adapter_name)
    if adapter is None:
        return {
            "status": "unsupported", "rule_id": rule_id,
            "adapter": adapter_name, "reason": "adapter_not_registered",
        }
    params = dict(simulation.get("params") or {})
    if isinstance(input_data, dict):
        supplied = input_data.get("params") if isinstance(input_data.get("params"), dict) else input_data
        for key, value in supplied.items():
            if key in ("student_result", "result", "student_answer", "answer", "output"):
                continue
            if key == "input" and isinstance(value, dict):
                params.update(value)
            else:
                params[key] = value
    try:
        correct, wrong = adapter(params)
    except Exception as exc:  # 参数/输入超出内核约定：返回错误，不编造结果
        return {
            "status": "unsupported", "rule_id": rule_id, "adapter": adapter_name,
            "reason": f"kernel_error:{type(exc).__name__}", "input": params,
        }
    differs = correct != wrong
    return {
        "status": "ok",
        "rule_id": rule_id,
        "method": item.get("method"),
        "adapter": adapter_name,
        "input": params,
        "correct": correct,
        "wrong": wrong,
        "differs": differs,
        "first_difference": _first_difference(correct, wrong),
    }


def _matches_value(student: Any, target: Any) -> bool:
    """结构化匹配：学生结果可以是完整结构或其中某个可观察字段。"""
    if student == target:
        return True
    if isinstance(student, dict) and isinstance(target, dict):
        shared = [key for key in student if key in target]
        if not shared:
            return False
        return all(_matches_value(student[key], target[key]) for key in shared)
    if isinstance(target, dict):
        for key in ("order", "steps", "events", "array", "distances", "distance", "routes", "stacks"):
            if key in target and _matches_value(student, target[key]):
                return True
    if isinstance(student, list) and isinstance(target, list):
        return student == target
    return False


def _student_values(observation: Any) -> list[Any]:
    if isinstance(observation, dict):
        values = []
        for key in (
            "student_result", "student_answer", "result", "answer", "output",
            "trace", "steps", "events", "order", "array", "distances", "routes",
            "stacks", "queue", "queue_trace",
        ):
            if key in observation and observation[key] is not None:
                values.append(observation[key])
        if values:
            return values
        nested = observation.get("observation")
        if nested is not None:
            return _student_values(nested)
        return []
    if observation is None:
        return []
    return [observation]


def _observation_matches(rule: dict[str, Any], observation: Any) -> bool:
    if observation is None:
        return False
    if rule.get("kind") == "simulate":
        input_data = observation if isinstance(observation, dict) else {}
        simulated = simulate_rule(rule, input_data)
        if simulated.get("status") != "ok" or not simulated.get("differs"):
            return False
        correct, wrong = simulated.get("correct"), simulated.get("wrong")
        for value in _student_values(observation):
            if _matches_value(value, wrong) and not _matches_value(value, correct):
                return True
        return False
    # 误解卡没有内核复算：只接受学生明确给出与该错误做法一致的行为文本，
    # 不做模糊猜测，避免随便一句答案也被强行归因。
    behavior = str(rule.get("wrong_behavior") or "").strip().casefold()
    if not behavior:
        return False
    texts: list[str] = []
    if isinstance(observation, str):
        texts.append(observation)
    elif isinstance(observation, dict):
        for key in ("wrong_behavior", "behavior", "claim", "reason", "text", "answer", "result"):
            value = observation.get(key)
            if isinstance(value, str):
                texts.append(value)
        if observation.get("rule_id") == rule.get("id"):
            return True
    return any(behavior in text.strip().casefold() for text in texts if text.strip())


def match_candidates(
    method: str, kg_node_uid: str | None = None, observation: Any = None,
) -> list[dict[str, Any]]:
    """最多返回 3 条程序可对照候选；一条对不上返回空列表。"""
    if method not in METHOD_NAMES:
        return []
    matches: list[dict[str, Any]] = []
    for rule in rules_for_method(method, kg_node_uid):
        if not _observation_matches(rule, observation):
            continue
        matches.append({
            "rule_id": rule.get("id"),
            "method": rule.get("method"),
            "kg_node_uid": rule.get("kg_node_uid"),
            "kg_node_name": rule.get("kg_node_name"),
            "title": rule.get("title"),
            "kind": rule.get("kind"),
            "guess": f"我猜你可能是这么想的：{rule.get('wrong_behavior')}",
            "wrong_behavior": rule.get("wrong_behavior"),
            "observable": rule.get("observable"),
            "support": rule.get("support"),
            "refutation": rule.get("refutation"),
            "probe": rule.get("probe"),
            "source": rule.get("source"),
            "simulation": rule.get("simulation"),
            "basis": {
                "observable": rule.get("observable"),
                "support": rule.get("support"),
                "source": rule.get("source"),
            },
        })
        if len(matches) >= 3:
            break
    return matches
